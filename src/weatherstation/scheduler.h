#ifndef SCHEDULER_H
#define SCHEDULER_H

#include <stdint.h>

typedef struct {
    void (*fn)(void);    // funcion de la tarea
    uint16_t interval;   // periodo en ms
    uint16_t phase;      // retardo inicial en ms (escalona las tareas)
} sched_task_t;

#include <avr/pgmspace.h>

// Inicializa la tabla de tareas (almacenada en PROGMEM). El tick y
// el acceso al contador los gestiona el scheduler; sched_tick() debe
// llamarse desde una ISR de 1 ms.
void sched_init(const sched_task_t *tasks, uint32_t *next_run, uint8_t count);

// Incrementa el contador de ticks (llamar desde la ISR de TIMER0).
void sched_tick(void);

// Devuelve el contador de ticks (ms transcurridos).
uint32_t sched_get_tick(void);

// Devuelve el contador de ticks sin bloquear interrupciones (solo desde ISR).
uint32_t sched_get_tick_isr(void);

// Ejecuta las tareas que les toque (llamar desde el bucle principal).
void sched_manage(void);
void sched_manage_tasks(const sched_task_t *tasks, uint32_t *next_run, uint8_t count);

// Ultima tarea que empezo a ejecutarse (0xFF = ninguna). No se inicializa:
// sobrevive al reset por watchdog para poder diagnosticar cuelgues.
#define SCHED_NO_TASK 0xFF
extern volatile uint8_t sched_current_task;
extern volatile uint32_t sched_task_start;

// Pone el contador de ticks a cero. Solo debe llamarse en un arranque que
// no sea por watchdog (la RAM de .noinit no es fiable tras un power-on).
void sched_tick_reset(void);

#endif
