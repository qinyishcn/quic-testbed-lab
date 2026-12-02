#include "traffic_model.h"

#include <float.h>
#include <math.h>

enum {
    US_PER_SECOND = 1000000,
    PROBE_BW_INTERVAL_US = 2000000,
    PROBE_RTT_INTERVAL_US = 5000000,
    PROBE_RTT_DURATION_US = 200000
};

static uint64_t min_bits(uint64_t a, uint64_t b) { return a < b ? a : b; }
static uint64_t max_bits(uint64_t a, uint64_t b) { return a > b ? a : b; }

static uint64_t add_bounded(uint64_t a, uint64_t b)
{
    return a + min_bits(b, UINT64_MAX - a);
}

static uint64_t as_bits(double bits)
{
    return bits < (double)UINT64_MAX ? (uint64_t)bits : UINT64_MAX;
}

static double modeled_bw(const bbr3_traffic_model *m)
{
    return fmin(fmax(m->cycle_bw, m->prior_cycle_bw), m->bw_limit);
}

static double bdp_bits(const bbr3_traffic_model *m)
{
    return modeled_bw(m) * (double)m->min_rtt_us / US_PER_SECOND;
}

static uint64_t pipe_floor(const bbr3_traffic_model *m) { return 4 * m->config.mtu_bits; }

static void set_phase(bbr3_traffic_model *m, bbr3_traffic_phase phase)
{
    m->phase = phase;
    m->phase_at_us = m->now_us;
}

static void init_model(bbr3_traffic_model *m, const bbr3_traffic_event *e)
{
    *m = (bbr3_traffic_model){0};
    m->config.step_us = e->config.step_us ? e->config.step_us : 100;
    m->config.mtu_bits = e->config.mtu_bits ? e->config.mtu_bits : 9600;
    m->config.initial_rtt_us = e->config.initial_rtt_us ? e->config.initial_rtt_us : 250000;
    m->now_us = m->min_rtt_at_us = e->time_us;
    m->min_rtt_us = m->config.initial_rtt_us;
    m->cwnd_bits = 10 * m->config.mtu_bits;
    m->pacing_bps = 2.77 * (double)m->cwnd_bits * US_PER_SECOND / (double)m->min_rtt_us;
    m->quantum_bits = (double)m->config.mtu_bits;
    m->inflight_lo = m->inflight_hi = UINT64_MAX;
    m->bw_limit = DBL_MAX;
    m->initialized = 1;
    set_phase(m, BBR3_STARTUP);
}

static void update_rtt(bbr3_traffic_model *m, uint64_t rtt_us)
{
    if (!rtt_us)
        return;
    if (!m->have_rtt)
        m->round_end_us = m->now_us;
    if (!m->have_rtt || rtt_us <= m->min_rtt_us) {
        m->min_rtt_us = rtt_us;
        m->min_rtt_at_us = m->now_us;
        m->have_rtt = 1;
    }
    if (m->phase == BBR3_PROBE_RTT && m->probe_rtt_end_us &&
        (!m->probe_rtt_min_us || rtt_us < m->probe_rtt_min_us))
        m->probe_rtt_min_us = rtt_us;
}

static void sample_delivery(bbr3_traffic_model *m, const bbr3_traffic_event *e)
{
    uint64_t ack_span = m->now_us - m->sample_at_us;
    uint64_t sample_interval = max_bits(m->config.step_us, m->min_rtt_us / 4);
    uint64_t send_us = e->rtt_us ? m->now_us - e->rtt_us : 0;
    uint64_t send_span = 0;
    m->sample_acked_bits = add_bounded(m->sample_acked_bits, e->bits);
    if (ack_span < sample_interval)
        return;
    if (e->rtt_us && m->sample_has_send_time && send_us > m->sample_send_us)
        send_span = send_us - m->sample_send_us;
    double rate = (double)m->sample_acked_bits * US_PER_SECOND /
                  (double)max_bits(ack_span, send_span);
    if (!m->app_limited || rate >= fmax(m->cycle_bw, m->prior_cycle_bw)) {
        m->cycle_bw = fmax(m->cycle_bw, rate);
        m->round_peak_rate = fmax(m->round_peak_rate, rate);
    }
    m->sample_at_us = m->now_us;
    m->sample_send_us = send_us;
    m->sample_has_send_time = e->rtt_us != 0;
    m->sample_acked_bits = 0;
}

static void finish_round(bbr3_traffic_model *m)
{
    double feedback_bits = (double)m->round_acked_bits + (double)m->round_lost_bits;
    int high_loss = (double)m->round_lost_bits > 0.02 * feedback_bits;
    uint64_t inflight = m->loss_round_inflight_bits;

    if (high_loss && m->phase == BBR3_PROBE_BW_UP) {
        m->inflight_hi = max_bits(pipe_floor(m), min_bits(m->inflight_hi, inflight));
        set_phase(m, BBR3_PROBE_BW_DOWN);
    } else if (m->round_lost_bits && m->phase != BBR3_PROBE_BW_UP &&
               m->phase != BBR3_PROBE_BW_REFILL && m->phase != BBR3_PROBE_RTT) {
        double bw = modeled_bw(m);
        if (bw > 0.0)
            m->bw_limit = fmax(0.7 * bw, m->round_peak_rate);
        m->inflight_lo = max_bits(pipe_floor(m),
            as_bits(0.7 * (double)min_bits(m->cwnd_bits, m->inflight_lo)));
    }

    if (m->phase == BBR3_STARTUP && m->round_acked_bits && !m->app_limited) {
        double bw = modeled_bw(m);
        if (bw > 0.0 && bw >= 1.25 * m->startup_bw) {
            m->startup_bw = bw;
            m->startup_stalled_rounds = 0;
        } else if (bw > 0.0) {
            ++m->startup_stalled_rounds;
        }
    }
    if (m->phase == BBR3_STARTUP && (m->startup_stalled_rounds >= 3 || high_loss)) {
        set_phase(m, BBR3_DRAIN);
    } else if (m->phase == BBR3_PROBE_BW_REFILL) {
        set_phase(m, BBR3_PROBE_BW_UP);
    } else if (m->phase == BBR3_PROBE_BW_UP && !m->round_lost_bits &&
               m->inflight_hi != UINT64_MAX && !m->app_limited) {
        m->inflight_hi = add_bounded(m->inflight_hi, m->config.mtu_bits);
    }

    m->round_acked_bits = m->round_lost_bits = m->loss_round_inflight_bits = 0;
    m->round_peak_rate = 0.0;
    m->round_end_us = add_bounded(m->now_us, m->min_rtt_us);
}

static void advance_phase(bbr3_traffic_model *m)
{
    uint64_t elapsed = m->now_us - m->phase_at_us;
    double bdp = bdp_bits(m);
    switch (m->phase) {
    case BBR3_DRAIN:
        if ((double)m->inflight_bits <= fmax(bdp, (double)pipe_floor(m)))
            set_phase(m, BBR3_PROBE_BW_DOWN);
        break;
    case BBR3_PROBE_BW_DOWN:
        if ((double)m->inflight_bits <= fmax(bdp, (double)pipe_floor(m)) ||
            elapsed >= m->min_rtt_us)
            set_phase(m, BBR3_PROBE_BW_CRUISE);
        break;
    case BBR3_PROBE_BW_CRUISE:
        if (m->have_rtt && m->now_us - m->min_rtt_at_us >= PROBE_RTT_INTERVAL_US) {
            m->saved_cwnd_bits = m->cwnd_bits;
            m->probe_rtt_end_us = m->probe_rtt_min_us = 0;
            set_phase(m, BBR3_PROBE_RTT);
        } else if (elapsed >= PROBE_BW_INTERVAL_US && !m->app_limited) {
            m->prior_cycle_bw = m->cycle_bw;
            m->cycle_bw = 0.0;
            m->bw_limit = DBL_MAX;
            m->inflight_lo = UINT64_MAX;
            m->round_end_us = add_bounded(m->now_us, m->min_rtt_us);
            set_phase(m, BBR3_PROBE_BW_REFILL);
        }
        break;
    case BBR3_PROBE_BW_UP:
        if (elapsed >= m->min_rtt_us && (double)m->inflight_bits >= 1.25 * bdp)
            set_phase(m, BBR3_PROBE_BW_DOWN);
        else if (elapsed >= 2.0 * (double)m->min_rtt_us)
            set_phase(m, BBR3_PROBE_BW_DOWN);
        break;
    case BBR3_PROBE_RTT:
        if (!m->probe_rtt_end_us &&
            (double)m->inflight_bits <= fmax(0.5 * bdp, (double)pipe_floor(m))) {
            m->probe_rtt_end_us = add_bounded(m->now_us, PROBE_RTT_DURATION_US);
        } else if (m->probe_rtt_end_us && m->now_us >= m->probe_rtt_end_us && m->probe_rtt_min_us) {
            m->min_rtt_us = m->probe_rtt_min_us;
            m->min_rtt_at_us = m->now_us;
            m->cwnd_bits = m->saved_cwnd_bits;
            set_phase(m, BBR3_PROBE_BW_DOWN);
        }
        break;
    default:
        break;
    }
}

static void update_controls(bbr3_traffic_model *m, uint64_t acked_bits)
{
    static const double pacing_gain[] = {2.77, 1.0 / 2.77, 0.90, 1.0, 1.0, 1.25, 1.0};
    uint64_t floor = pipe_floor(m);
    double bw = modeled_bw(m);
    double gain = m->phase == BBR3_PROBE_BW_UP ? 2.25 : 2.0;
    uint64_t target = max_bits(floor, as_bits(gain * bdp_bits(m)));
    uint64_t cap = m->inflight_hi;
    if (m->phase == BBR3_PROBE_BW_CRUISE || m->phase == BBR3_PROBE_RTT)
        cap = cap == UINT64_MAX ? cap : as_bits(0.85 * (double)cap);
    cap = max_bits(floor, min_bits(cap, m->inflight_lo));

    if (bw > 0.0) {
        double rate = 0.99 * pacing_gain[m->phase] * bw;
        m->pacing_bps = m->phase == BBR3_STARTUP ? fmax(rate, m->pacing_bps) : rate;
    }
    double quantum_floor = (m->pacing_bps < 1200000.0 ? 1.0 : 2.0) * (double)m->config.mtu_bits;
    m->quantum_bits = fmax(quantum_floor, fmin(m->pacing_bps / 1000.0, 524288.0));
    m->credit_bits = fmin(m->credit_bits, m->quantum_bits);

    if (m->phase == BBR3_STARTUP) {
        if (m->cwnd_bits < target || m->cwnd_bits <= 10 * m->config.mtu_bits)
            m->cwnd_bits = add_bounded(m->cwnd_bits, acked_bits);
    } else if (m->phase == BBR3_PROBE_RTT) {
        m->cwnd_bits = min_bits(m->cwnd_bits, max_bits(floor, as_bits(0.5 * bdp_bits(m))));
    } else if (bw > 0.0) {
        m->cwnd_bits = min_bits(target, add_bounded(m->cwnd_bits, acked_bits));
    }
    m->cwnd_bits = max_bits(floor, min_bits(m->cwnd_bits, cap));
}

static double credit_at(const bbr3_traffic_model *m, uint64_t t)
{
    return fmin(m->quantum_bits,
                m->credit_bits + m->pacing_bps * (double)(t - m->now_us) / US_PER_SECOND);
}

static bbr3_traffic_output next_send(const bbr3_traffic_model *m)
{
    if (!m->backlog_bits || m->inflight_bits >= m->cwnd_bits || m->now_us == UINT64_MAX)
        return (bbr3_traffic_output){0};
    uint64_t budget = min_bits(m->backlog_bits, m->cwnd_bits - m->inflight_bits);
    /* Feedback can alter an outstanding proposal without pushing its time back by a full step. */
    uint64_t time = m->next.bits ? m->next.time_us : add_bounded(m->now_us, m->config.step_us);
    double credit = credit_at(m, time);
    if (credit < 1.0) {
        uint64_t wait = as_bits(ceil((1.0 - credit) * US_PER_SECOND / m->pacing_bps));
        time = add_bounded(time, max_bits(wait, 1));
        credit = credit_at(m, time);
    }
    uint64_t bits = min_bits(budget, as_bits(credit));
    return bits ? (bbr3_traffic_output){time, bits} : (bbr3_traffic_output){0};
}

int bbr3_traffic_step(bbr3_traffic_model *m, const bbr3_traffic_event *e,
                      bbr3_traffic_output *out)
{
    if (!m || !e || !out || e->type < BBR3_TRAFFIC_INIT || e->type > BBR3_TRAFFIC_SEND)
        return BBR3_TRAFFIC_INVALID;
    if (e->type == BBR3_TRAFFIC_INIT) {
        if (e->config.mtu_bits > UINT64_MAX / 10)
            return BBR3_TRAFFIC_INVALID;
        init_model(m, e);
        *out = m->next;
        return BBR3_TRAFFIC_OK;
    }
    if (!m->initialized || !e->bits)
        return BBR3_TRAFFIC_INVALID;
    if (e->type == BBR3_TRAFFIC_SEND && (!m->next.bits || e->time_us != m->next.time_us ||
                                        e->bits != m->next.bits)) {
        *out = m->next;
        return BBR3_TRAFFIC_STALE_SEND;
    }
    if (e->time_us < m->now_us || (m->next.bits && e->time_us > m->next.time_us) ||
        (e->type == BBR3_TRAFFIC_APP_DATA && e->bits > UINT64_MAX - m->backlog_bits) ||
        ((e->type == BBR3_TRAFFIC_ACK || e->type == BBR3_TRAFFIC_LOSS) && e->bits > m->inflight_bits) ||
        (e->type == BBR3_TRAFFIC_ACK && e->rtt_us > e->time_us))
        return BBR3_TRAFFIC_INVALID;

    m->credit_bits = credit_at(m, e->time_us);
    m->now_us = e->time_us;
    if (e->type == BBR3_TRAFFIC_APP_DATA) {
        m->backlog_bits += e->bits;
    } else if (e->type == BBR3_TRAFFIC_SEND) {
        if (!m->inflight_bits && !m->sample_acked_bits) {
            m->sample_at_us = m->sample_send_us = m->now_us;
            m->sample_has_send_time = 1;
            m->round_end_us = add_bounded(m->now_us, m->min_rtt_us);
        }
        m->credit_bits = fmax(0.0, m->credit_bits - (double)e->bits);
        m->backlog_bits -= e->bits;
        m->inflight_bits += e->bits;
        m->app_limited = m->backlog_bits == 0;
        m->next = (bbr3_traffic_output){0};
    } else {
        uint64_t acked = e->type == BBR3_TRAFFIC_ACK ? e->bits : 0;
        if (acked) {
            update_rtt(m, e->rtt_us);
            sample_delivery(m, e);
            m->round_acked_bits = add_bounded(m->round_acked_bits, acked);
        } else {
            m->round_lost_bits = add_bounded(m->round_lost_bits, e->bits);
            m->loss_round_inflight_bits = max_bits(m->loss_round_inflight_bits, m->inflight_bits);
        }
        m->inflight_bits -= e->bits;
        if (m->now_us >= m->round_end_us)
            finish_round(m);
        advance_phase(m);
        update_controls(m, acked);
    }
    m->next = next_send(m);
    *out = m->next;
    return BBR3_TRAFFIC_OK;
}
