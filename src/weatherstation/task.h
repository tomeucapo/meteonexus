#ifndef TASK_H
#define TASK_H

#include <stdint.h>
#include <avr/pgmspace.h>
#include "scheduler.h"

void task_init(void);

// Nombre en flash de la tarea `idx` (para el informe de reset por watchdog).
PGM_P task_name_P(uint8_t idx);

#endif
