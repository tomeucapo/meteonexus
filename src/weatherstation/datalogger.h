#ifndef DATALOGGER_H
#define DATALOGGER_H

#include <stdint.h>

// ======================================================
// DATALOGGER MULTINODO
// Cada registro guarda el ID del nodo y las magnitudes que
// ese nodo mide. El nodo central es 0; los remotos LoRa
// empiezan en 1. Los bits de `flags` indican que campos son
// validos (un nodo remoto no mide viento ni lluvia, y el
// central no mide bateria).
// ======================================================

#define DATALOGGER_NODE_LOCAL 0

#define DATALOGGER_HAS_WIND    (1 << 0)
#define DATALOGGER_HAS_TEMP    (1 << 1)
#define DATALOGGER_HAS_RAIN    (1 << 2)
#define DATALOGGER_HAS_HUM     (1 << 3)
#define DATALOGGER_HAS_PRESS   (1 << 4)
#define DATALOGGER_HAS_BATTERY (1 << 5)
// Magnitudes del nodo central (sin bateria). Los nodos remotos anaden
// DATALOGGER_HAS_BATTERY cuando la trama trae tension de bateria.
#define DATALOGGER_HAS_ALL     0x1F

// Lectura compacta ya escalada. Se serializa a 24 B en la EEPROM.
typedef struct {
    uint32_t uptime_s;
    uint16_t wind_x10;
    int16_t temp_x10;
    uint16_t hum_x10;
    uint16_t press_x10;
    uint16_t battery_mv;
    uint32_t rain_tips;
    uint8_t node_id;
    uint8_t flags;
} datalogger_record_t;

// Inicializa el almacenamiento y recupera el estado del buffer.
void datalogger_init(void);

// Habilita o deshabilita el registro periodico. La configuracion se guarda
// en la EEPROM interna del ATmega para conservarla entre reinicios.
void datalogger_set_enabled(uint8_t enabled);

// Indica si el datalogger esta habilitado.
uint8_t datalogger_is_enabled(void);

// Rellena `record` convirtiendo y acotando las medidas; no escribe en EEPROM.
// Los campos cuyo bit de `flags` no este activo se guardan a cero, para que
// un nodo que no mide esa magnitud no deje valores enganosos.
void datalogger_record_set(datalogger_record_t *record, uint8_t node_id,
                           uint8_t flags, uint32_t uptime_s,
                           float wind_kmh, float temp_c, float hum_rh,
                           float press_hpa, uint32_t rain_tips,
                           uint16_t battery_mv);

// Serializa y guarda el registro en el buffer circular de la EEPROM.
void datalogger_write(const datalogger_record_t *record);

// Vuelca por UART las lecturas, de la mas antigua a la mas nueva.
// node_filter < 0 vuelca todos los nodos; si no, solo ese ID.
void datalogger_dump(int8_t node_filter);

// Numero total de lecturas guardadas desde el inicio del buffer.
uint32_t datalogger_count(void);

#endif
