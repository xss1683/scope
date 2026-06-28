/**
  ******************************************************************************
  * @file    button.h
  * @brief   PB8 用户按键轮询消抖，控制示波器开始/停止。
  *          轮询方式比 EXTI 更简单、更易调试。
  ******************************************************************************
  */
#ifndef __BUTTON_H__
#define __BUTTON_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

void button_init(void);
void button_poll_1ms(void);
uint8_t button_take_pressed_event(void);

#ifdef __cplusplus
}
#endif
#endif /* __BUTTON_H__ */