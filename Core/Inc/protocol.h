/**
  ******************************************************************************
  * @file    protocol.h
  * @brief   串口协议模块：文本命令解析、二进制波形帧打包与发送。
  *          命令格式: <CMD> <PARAM1> <PARAM2> ...\n
  *          响应: OK / ERR <CODE>
  ******************************************************************************
  */
#ifndef __PROTOCOL_H__
#define __PROTOCOL_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

/* 协议帧常量 */
#define PROTO_MAGIC_0    0xA5U
#define PROTO_MAGIC_1    0x5AU
#define PROTO_VERSION    0x01U
#define PROTO_TYPE_WAVE  0x01U

/* flags 位定义 */
#define PROTO_FLAG_SAMPLING     0x01U
#define PROTO_FLAG_TRIGGERED    0x02U
#define PROTO_FLAG_SINGLE_DONE  0x04U
#define PROTO_FLAG_ADC_OVF      0x08U
#define PROTO_FLAG_UART_BUSY    0x10U

void protocol_init(void);
void protocol_process(void);
void protocol_on_rx_byte(uint8_t byte);
void protocol_on_tx_complete(void);
void protocol_send_ok(void);
void protocol_send_err(const char *code);
int  protocol_send_scope_frame(void);

#ifdef __cplusplus
}
#endif
#endif /* __PROTOCOL_H__ */