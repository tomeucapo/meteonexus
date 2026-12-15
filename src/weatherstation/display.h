#ifndef DISPLAY_H
#define DISPLAY_H

#include <stdint.h>

void display_init(void);
void display_update_if_idle(void);
void display_show_welcome(void);
void display_show(uint32_t now_ms);
void display_set_view_mode(uint8_t view_mode);
uint8_t display_get_view_mode(void);
uint8_t display_next_view_mode(void);
void display_add_temp_sample(float temperature);

// Autoapagado anti burn-in y control de encendido.
void display_set_enabled(uint8_t enabled);
uint8_t display_is_enabled(void);
void display_note_activity(void);

#endif
