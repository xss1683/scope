/**
  ******************************************************************************
  * @file    app.c
  * @brief   应用层协调器：轮询按键、处理串口命令、示波器帧准备、信号发生器管理。
  *          通过超级循环执行，不引入 RTOS。
  ******************************************************************************
  */
#include "app.h"
#include "button.h"
#include "scope.h"
#include "signal_gen.h"
#include "protocol.h"

app_state_t app_state = APP_STATE_IDLE;
static uint32_t error_code = 0;
static void app_handle_error(void) {
  (void)error_code;  /* v1: 仅记录，后续可扩展为日志/恢复逻辑 */
  app_state = APP_STATE_IDLE;
}

void app_init(void)
{
  app_state = APP_STATE_IDLE;
  error_code = 0;

  /* 初始化各子模块 */
  button_init();
  scope_init();
  siggen_init();
  protocol_init();
}

void app_request_scope_start(void)
{
  if (app_state != APP_STATE_IDLE) return;

  scope_start();
  app_state = APP_STATE_SCOPE_RUN;
}

void app_request_scope_stop(void)
{
  scope_stop();
  app_state = APP_STATE_IDLE;
}

void app_set_error(uint32_t code)
{
  error_code = code;
  app_state = APP_STATE_ERROR;
}

void app_task(void)
{
  /* 按键轮询与事件处理（需要 PB8 硬件上拉，暂时从协议控制） */
  button_poll_1ms();
  (void)button_take_pressed_event();  /* TODO: PB8 需外接上拉电阻 */

  /* 处理串口命令 */
  protocol_process();

  /* 处理示波器任务（DMA 半满/全满 -> 触发 -> 截帧） */
  scope_process();

  /* 处理信号发生器（当前只需处理配置变更） */
  siggen_process();

  /* 错误状态处理 */
  if (app_state == APP_STATE_ERROR) {
    /* 可扩展：记录错误日志，尝试恢复等 */
    app_handle_error();
  }
}