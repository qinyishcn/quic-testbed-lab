#include "traffic_model.h"

#include <inttypes.h>
#include <stdio.h>

enum { STEP_US = 100, RTT_US = 20000, APP_BITS = 320000, ACK_QUEUE_SIZE = RTT_US / STEP_US + 2 };

int main(void)
{
    bbr3_traffic_model model = {0};
    bbr3_traffic_output next;
    bbr3_traffic_event event = {
        .type = BBR3_TRAFFIC_INIT,
        .config = {.step_us = STEP_US, .mtu_bits = 9600, .initial_rtt_us = RTT_US}
    };
    bbr3_traffic_event acks[ACK_QUEUE_SIZE];
    size_t first = 0;
    size_t queued = 0;
    uint64_t sent = 0;
    uint64_t acked = 0;
    uint64_t last_send = 0;
    unsigned window_stalls = 0;

    if (bbr3_traffic_step(&model, &event, &next) != BBR3_TRAFFIC_OK)
        return 1;
    event = (bbr3_traffic_event){.type = BBR3_TRAFFIC_APP_DATA, .bits = APP_BITS};
    if (bbr3_traffic_step(&model, &event, &next) != BBR3_TRAFFIC_OK)
        return 1;

    puts("time_us,bits,kind");
    while (next.bits || queued) {
        if (queued && (!next.bits || acks[first].time_us <= next.time_us)) {
            /* Feedback wins a tie. The returned send proposal replaces the old one. */
            event = acks[first];
            first = (first + 1) % ACK_QUEUE_SIZE;
            --queued;
            if (bbr3_traffic_step(&model, &event, &next) != BBR3_TRAFFIC_OK)
                return 1;
            acked += event.bits;
            continue;
        }

        event = (bbr3_traffic_event){
            .type = BBR3_TRAFFIC_SEND, .time_us = next.time_us, .bits = next.bits
        };
        if (bbr3_traffic_step(&model, &event, &next) != BBR3_TRAFFIC_OK)
            return 1;

        /* Insert the committed bits into the demo network, which returns a fixed-RTT ACK. */
        printf("%" PRIu64 ",%" PRIu64 ",send\n", event.time_us, event.bits);
        if (queued == ACK_QUEUE_SIZE)
            return 1;
        acks[(first + queued) % ACK_QUEUE_SIZE] = (bbr3_traffic_event){
            .type = BBR3_TRAFFIC_ACK, .time_us = event.time_us + RTT_US,
            .bits = event.bits, .rtt_us = RTT_US
        };
        ++queued;
        sent += event.bits;
        last_send = event.time_us;
        if (!next.bits && sent < APP_BITS)
            ++window_stalls;
    }

    fprintf(stderr, "sent=%" PRIu64 " bit, acked=%" PRIu64 " bit, last_send=%" PRIu64
                    " us, window_stalls=%u\n", sent, acked, last_send, window_stalls);
    return (sent == APP_BITS && acked == sent && window_stalls != 0 && model.inflight_bits == 0)
        ? 0 : 1;
}
