/**
  ******************************************************************************
  * @file    app.h
  * @brief   顶层应用状态机与模块协调。
  *          按键事件、命令处理、示波器帧发送、全局状态切换均在此调用。
  ******************************************************************************
  */
#ifndef __APP_H__
#define __APP_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"
#include "scope.h"

/* 应用顶层状态 */
typedef enum {
  APP_STATE_IDLE = 0,
  APP_STATE_SCOPE_RUN,
  APP_STATE_ERROR
} app_state_t;

extern app_state_t app_state;

void app_init(void);
void app_task(void);
void app_request_scope_start(void);
void app_request_scope_stop(void);
void app_set_error(uint32_t error_code);

#ifdef __cplusplus
}
#endif
#endif /* __APP_H__ */