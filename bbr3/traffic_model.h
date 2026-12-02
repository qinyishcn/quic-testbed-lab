#ifndef BBR3_TRAFFIC_MODEL_H
#define BBR3_TRAFFIC_MODEL_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    BBR3_TRAFFIC_INIT,
    BBR3_TRAFFIC_APP_DATA,
    BBR3_TRAFFIC_ACK,
    BBR3_TRAFFIC_LOSS,
    BBR3_TRAFFIC_SEND
} bbr3_traffic_event_type;

typedef enum {
    BBR3_STARTUP, BBR3_DRAIN, BBR3_PROBE_BW_DOWN, BBR3_PROBE_BW_CRUISE,
    BBR3_PROBE_BW_REFILL, BBR3_PROBE_BW_UP, BBR3_PROBE_RTT
} bbr3_traffic_phase;

typedef struct {
    uint64_t step_us;         /* Default: 100 us. */
    uint64_t mtu_bits;        /* Default: 9600 bits on the same accounting basis as data. */
    uint64_t initial_rtt_us;  /* Default: 250000 us, until an RTT is measured. */
} bbr3_traffic_config;

typedef struct {
    bbr3_traffic_event_type type;
    uint64_t time_us;
    uint64_t bits;                /* New data, newly acked/lost bits, or exact planned send. */
    uint64_t rtt_us;              /* ACK only. Zero means no RTT sample. */
    bbr3_traffic_config config;   /* INIT only. Zero fields select defaults. */
} bbr3_traffic_event;

typedef struct {
    uint64_t time_us;
    uint64_t bits;                /* Zero means no scheduled send. */
} bbr3_traffic_output;

/* Allocate one zero-initialized state per sender/path. Call INIT before other events. */
typedef struct {
    bbr3_traffic_config config;
    bbr3_traffic_output next;
    bbr3_traffic_phase phase;
    uint64_t now_us, backlog_bits, inflight_bits, cwnd_bits, min_rtt_us, min_rtt_at_us;
    uint64_t phase_at_us, round_end_us, round_acked_bits, round_lost_bits;
    uint64_t sample_at_us, sample_send_us, sample_acked_bits, loss_round_inflight_bits;
    uint64_t probe_rtt_end_us, probe_rtt_min_us, saved_cwnd_bits;
    double pacing_bps, quantum_bits, credit_bits;
    double cycle_bw, prior_cycle_bw, bw_limit, round_peak_rate, startup_bw;
    uint64_t inflight_lo, inflight_hi;
    unsigned startup_stalled_rounds;
    int initialized, have_rtt, sample_has_send_time, app_limited;
} bbr3_traffic_model;

enum {
    BBR3_TRAFFIC_OK = 0,
    BBR3_TRAFFIC_INVALID = -1,
    BBR3_TRAFFIC_STALE_SEND = -2
};

/*
 * Return the latest proposal in out. It replaces the previous proposal.
 * Commit a due proposal with SEND before inserting its bits into the network.
 * At the same timestamp, handle ACK/LOSS/APP_DATA before SEND.
 * Invalid events leave state and output unchanged. A stale SEND returns the
 * currently valid proposal without changing state. out must not alias model->next.
 */
int bbr3_traffic_step(bbr3_traffic_model *model, const bbr3_traffic_event *event,
                      bbr3_traffic_output *out);

#ifdef __cplusplus
}
#endif

#endif
