#ifndef EEPROM_H
#define EEPROM_H

#include <stdint.h>

// Tamano serializado de cada registro (debe coincidir con datalogger.c).
#define EEPROM_REC_SIZE 24

// Backend de almacenamiento EEPROM I2C 24LC64.
void eeprom_init(void);

// Escribe los EEPROM_REC_SIZE bytes serializados del registro en el buffer
// circular.
void eeprom_write_record(const uint8_t *record);

// Lee un registro usando su indice cronologico (0 = mas antiguo).
// El caller proporciona un buffer de al menos EEPROM_REC_SIZE bytes.
uint8_t eeprom_read_record(uint32_t index, uint8_t *record);

// Indice del primer registro disponible en orden cronologico.
uint32_t eeprom_oldest_index(void);

// Numero total de lecturas almacenadas desde el inicio del buffer.
uint32_t eeprom_count(void);

// Numero de registros que caben en el buffer circular.
uint16_t eeprom_record_capacity(void);

// Estado del backend.
uint8_t eeprom_is_present(void);
uint8_t eeprom_write_failed(void);

#endif
