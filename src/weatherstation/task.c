#ifndef F_CPU
#define F_CPU 8000000UL
#endif

#include "task.h"

#include <avr/interrupt.h>

#include "datalogger.h"
#include "display.h"
#include "ds18b20.h"
#include "lora.h"
#include "mcp23017.h"
#include "bme280.h"
#include "prediction.h"
#include "scheduler.h"
#include "uart.h"
#include "serial_commands.h"

#define RAIN_MM_PER_TIP 0.3f
#define TEMP_SAMPLE_MS 15000UL
#define BTN_MCP_PORT MCP23017_PORTA
#define BTN_MCP_PIN 7

extern volatile uint32_t rain_count;
extern float rain_rate_mm_h;
extern float velocidad;
extern float current_temp;
extern float bme_temp;
extern float bme_hum;
extern float bme_press;
extern uint8_t bme_present;
extern uint8_t bme_data_valid;
extern volatile uint8_t mcp_led_state;
extern uint8_t mcp_present;

extern void calculate_anemo_velocity(void);

static uint32_t rain_rate_last_tick = 0;
static uint32_t rain_rate_last_count = 0;
static uint8_t rain_rate_initialized = 0;

static uint32_t rain_rate_get_count(void)
{
    uint32_t count;
    uint8_t saved_sreg = SREG;
    cli();
    count = rain_count;
    SREG = saved_sreg;
    return count;
}

static void update_rain_rate(void)
{
    uint32_t count = rain_rate_get_count();
    uint32_t now = sched_get_tick();
    uint32_t elapsed_ms;

    if(!rain_rate_initialized)
    {
        rain_rate_last_count = count;
        rain_rate_last_tick = now;
        rain_rate_initialized = 1;
        return;
    }

    elapsed_ms = now - rain_rate_last_tick;
    if(elapsed_ms >= 1000)
    {
        uint32_t tips = count - rain_rate_last_count;
        rain_rate_mm_h = tips ?
            tips * RAIN_MM_PER_TIP * 3600000.0f / elapsed_ms : 0.0f;
        rain_rate_last_count = count;
        rain_rate_last_tick = now;
    }
}

static int8_t preferred_ext_node(void)
{
    if(lora_get_node(0)->ok)
        return 0;
    if(lora_get_node(1)->ok)
        return 1;
    return -1;
}

// Actualiza la velocidad del viento a partir del periodo medido por ICP1.
static void task_anemo(void)
{
    calculate_anemo_velocity();
}

// Recalcula la intensidad de lluvia desde el contador de pulsos.
static void task_rain_rate(void)
{
    update_rain_rate();
}

// Lee los sensores cuando la UART esta libre y guarda muestras para la grafica.
static void task_sensors(void)
{
    static uint32_t last_sample = 0;
    static uint8_t conv_started = 0;
    uint32_t now;
    bme280_data_t bd;

    if(!uart_rx_available())
    {
        if(conv_started)
            current_temp = ds18b20_read_temp();
        conv_started = ds18b20_start_conversion();
        if(!conv_started)
            current_temp = DS18B20_ERROR_TEMP;

        if(bme_present)
        {
            if(bme280_read(&bd) == 0)
            {
                bme_temp = bd.temperature;
                bme_hum = bd.humidity;
                bme_press = bd.pressure;
                bme_data_valid = 1;
            }
            else
                bme_data_valid = 0;
        }
    }

    now = sched_get_tick();
    if((now - last_sample) >= TEMP_SAMPLE_MS)
    {
        float sample = current_temp;
        int8_t remote = preferred_ext_node();

        last_sample = now;
        if(sample == DS18B20_ERROR_TEMP && remote >= 0)
            sample = lora_get_node((uint8_t)remote)->temp_x10 / 10.0f;
        if(sample == DS18B20_ERROR_TEMP && bme_present && bme_data_valid)
            sample = bme_temp;
        display_add_temp_sample(sample);
    }
}

// Ultimo `seq` guardado de cada nodo remoto: evita repetir en la EEPROM la
// misma trama cuando el log corre mas a menudo que el envio del nodo.
static uint16_t remote_last_seq[LORA_NODE_COUNT];
static uint8_t remote_seq_known[LORA_NODE_COUNT];

static uint8_t remote_is_new(uint8_t index, uint16_t seq)
{
    if(remote_seq_known[index] && remote_last_seq[index] == seq)
        return 0;

    remote_last_seq[index] = seq;
    remote_seq_known[index] = 1;
    return 1;
}

// Escribe una lectura periodica por nodo en EEPROM y agrega al predictor.
// El nodo 0 guarda solo sus sensores locales; cada nodo remoto guarda sus
// propias medidas. Para el predictor se mantienen las prioridades de siempre:
// - Presion: prioriza el BME280 local (resolucion 0.1 hPa y sin saltos por
//   desnivel o cortes de enlace respecto al nodo de la finca); fallback al remoto.
// - Humedad: prioriza el nodo remoto (unico sensor de humedad exterior en la
//   finca); fallback al BME280 local interior.
// - Temperatura: prioriza exterior (promedio DS18B20 + nodo remoto si ambos
//   estan disponibles, o el que este activo); fallback al BME280 interior.
static void task_log(void)
{
    uint32_t rain;
    uint32_t now;
    float tlog = DS18B20_ERROR_TEMP;
    float hlog = 0.0f;
    float plog = 0.0f;
    float local_temp;
    uint8_t local_flags;
    int8_t remote = preferred_ext_node();
    const lora_remote_data_t *node = (remote >= 0) ?
                                     lora_get_node((uint8_t)remote) : 0;
    uint8_t local_bme_ok = (bme_present && bme_data_valid);
    datalogger_record_t record;

    // 1. Temperatura exterior: DS18B20 base + nodo remoto finca
    if(current_temp != DS18B20_ERROR_TEMP && node)
        tlog = (current_temp + (node->temp_x10 / 10.0f)) * 0.5f;
    else if(current_temp != DS18B20_ERROR_TEMP)
        tlog = current_temp;
    else if(node)
        tlog = node->temp_x10 / 10.0f;
    else if(local_bme_ok)
        tlog = bme_temp;

    // 2. Humedad exterior: prioriza el nodo remoto de la finca
    if(node)
        hlog = node->hum_x10 / 10.0f;
    else if(local_bme_ok)
        hlog = bme_hum;

    // 3. Presion barometrica: prioriza el BME280 local (0.1 hPa, continuo)
    if(local_bme_ok)
        plog = bme_press;
    else if(node)
        plog = node->press_hpa;

    now = sched_get_tick();
    cli();
    rain = rain_count;
    sei();

    // Predictor: muestra agregada (exterior + finca + BME interior).
    datalogger_record_set(&record, DATALOGGER_NODE_LOCAL, DATALOGGER_HAS_ALL,
                          now / 1000, velocidad, tlog, hlog, plog, rain, 0);
    pred_add_sample(record.temp_x10,
                    record.hum_x10,
                    record.press_x10,
                    (int16_t)record.wind_x10);

    if(!datalogger_is_enabled())
        return;

    // Nodo central (ID 0): solo los sensores de la propia estacion.
    local_temp = (current_temp != DS18B20_ERROR_TEMP) ? current_temp :
                 (local_bme_ok ? bme_temp : 0.0f);
    local_flags = DATALOGGER_HAS_WIND | DATALOGGER_HAS_RAIN;
    if(current_temp != DS18B20_ERROR_TEMP || local_bme_ok)
        local_flags |= DATALOGGER_HAS_TEMP;
    if(local_bme_ok)
        local_flags |= DATALOGGER_HAS_HUM | DATALOGGER_HAS_PRESS;

    datalogger_record_set(&record, DATALOGGER_NODE_LOCAL, local_flags,
                          now / 1000, velocidad, local_temp, bme_hum,
                          bme_press, rain, 0);
    datalogger_write(&record);

    // Nodos remotos: cada uno guarda sus propias medidas. Solo se escribe
    // cuando llega una trama nueva para no gastar EEPROM con datos repetidos.
    for(uint8_t i = 0; i < LORA_NODE_COUNT; i++)
    {
        const lora_remote_data_t *ext = lora_get_node(i);

        if(ext && ext->ok && remote_is_new(i, ext->seq))
        {
            uint8_t remote_flags = DATALOGGER_HAS_TEMP | DATALOGGER_HAS_HUM |
                                   DATALOGGER_HAS_PRESS;

            // Las tramas v2/v1 no traen bateria (battery_mv = 0).
            if(ext->battery_mv)
                remote_flags |= DATALOGGER_HAS_BATTERY;

            datalogger_record_set(&record, (uint8_t)(i + 1), remote_flags,
                                  now / 1000, 0.0f,
                                  ext->temp_x10 / 10.0f,
                                  ext->hum_x10 / 10.0f,
                                  (float)ext->press_hpa, 0, ext->battery_mv);
            datalogger_write(&record);
        }
    }
}

// Lee el boton con antirrebote. Si la pantalla esta apagada la despierta;
// si ya esta encendida, cambia el modo de pantalla.
static void task_button(void)
{
    static uint8_t stable = 1;
    static uint8_t counter = 0;
    uint8_t raw;

    if(!mcp_present)
        return;

    raw = mcp23017_read_pin(BTN_MCP_PORT, BTN_MCP_PIN);
    if(raw == stable)
    {
        counter = 0;
        return;
    }

    if(++counter >= 3)
    {
        stable = raw;
        counter = 0;
        if(stable == 0)
        {
            if(!display_is_enabled())
            {
                display_note_activity();
            }
            else
            {
                display_note_activity();
                display_next_view_mode();
                display_update_if_idle();
            }
        }
    }
}

// Replica en el LED MCP el estado periodico del LED local.
static void task_mcp_led(void)
{
    static uint8_t last_state = 0;

    if(!mcp_present || mcp_led_state == last_state)
        return;

    last_state = mcp_led_state;
    mcp23017_write_pin(MCP23017_PORTB, 0, last_state);
}

static const sched_task_t task_list[] PROGMEM = {
    { task_anemo,           50,     0 },
    { task_rain_rate,      250,     0 },
    { task_button,          50,     0 },
    { task_mcp_led,        100,     0 },
    { task_serial,           5,     0 },
    { lora_task,           100,     0 },
    { display_update_if_idle, 1000, 0 },
    { task_sensors,       2000,   100 },
    { task_log,          60000,  3000 }
};

#define TASK_COUNT (uint8_t)(sizeof(task_list) / sizeof(task_list[0]))

static uint32_t task_next_run[TASK_COUNT];

void task_init(void)
{
    sched_init(task_list, task_next_run, TASK_COUNT);
}

// Nombres en flash y tabla de punteros tambien en flash: asi el informe de
// reset no gasta RAM (un switch generaria una tabla de saltos en .data).
static const char task_name_0[] PROGMEM = "anemo";
static const char task_name_1[] PROGMEM = "rain_rate";
static const char task_name_2[] PROGMEM = "button";
static const char task_name_3[] PROGMEM = "mcp_led";
static const char task_name_4[] PROGMEM = "serial";
static const char task_name_5[] PROGMEM = "lora";
static const char task_name_6[] PROGMEM = "display";
static const char task_name_7[] PROGMEM = "sensors";
static const char task_name_8[] PROGMEM = "log";
static const char task_name_none[] PROGMEM = "none";

static const char *const task_names[] PROGMEM = {
    task_name_0, task_name_1, task_name_2, task_name_3, task_name_4,
    task_name_5, task_name_6, task_name_7, task_name_8
};

PGM_P task_name_P(uint8_t idx)
{
    if(idx >= TASK_COUNT)
        return task_name_none;

    return (PGM_P)pgm_read_word(&task_names[idx]);
}

void sched_manage(void)
{
    sched_manage_tasks(task_list, task_next_run, TASK_COUNT);
}
