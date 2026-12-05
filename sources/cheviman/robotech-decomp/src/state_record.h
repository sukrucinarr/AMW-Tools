/**
 *    Name:        state_record.h
 *    Description: what the Direct3D bridge calls to record each picture and the game's state with it
 *                 (state_record.c)
 *    Version:     0.1.0
 *    Created:     30-11-2026
 *    Modified:    30-11-2026
 *    Author:      Sebastian Toyos
 */
#ifndef STATE_RECORD_H
#define STATE_RECORD_H

#include <stddef.h>
#include <stdint.h>

int record_PicturesOn(void);        /* ROBOTECH_RECORD_PICTURES is set */
/* A picture about to be presented, as the bytes of its BMP; none when it could not be read back */
void record_Picture(unsigned picture, const uint8_t *bmp, size_t size);
/* The state with that picture; nothing without ROBOTECH_RECORD_STATE */
void record_State(unsigned picture);
/* The run's last picture has been presented, and they were so many: ends both recordings */
void record_End(unsigned pictures);

#endif
