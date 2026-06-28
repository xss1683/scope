/**
  ******************************************************************************
  * @file    button.c
  * @brief   PB8 按键消抖实现：每 1ms 轮询一次，按下 20ms 确认有效。
  ******************************************************************************
  */
#include "button.h"
#include "main.h"

#define BTN_DEBOUNCE_MS   20U

static uint8_t pressed_pending = 0;
static uint16_t cnt = 0;

void button_init(void)
{
  GPIO_InitTypeDef s = {0};
  __HAL_RCC_GPIOB_CLK_ENABLE();

  s.Pin = BTN_USER_PIN;
  s.Mode = GPIO_MODE_INPUT;
  s.Pull = GPIO_PULLUP;          /* 开发板按键默认高电平，按下接地 */
  s.Speed = GPIO_SPEED_FREQ_LOW;
  HAL_GPIO_Init(BTN_USER_GPIO_PORT, &s);
}

/* 在主循环 1ms 周期调用，或在 SysTick 中调用 */
void button_poll_1ms(void)
{
  if (HAL_GPIO_ReadPin(BTN_USER_GPIO_PORT, BTN_USER_PIN) == GPIO_PIN_RESET) {
    if (cnt < 0xFFFFU) cnt++;
  } else {
    cnt = 0;
  }

  if (cnt >= BTN_DEBOUNCE_MS && !pressed_pending) {
    pressed_pending = 1;
    cnt = 0;
  }
}

uint8_t button_take_pressed_event(void)
{
  if (pressed_pending) {
    pressed_pending = 0;
    return 1;
  }
  return 0;
}