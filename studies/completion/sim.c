/* Single-path picoquic with simulated time. Each UE has its own client/server pair.
 * Only the shared uplink queue can see more than one UE. Times are microseconds. */
#include <arpa/inet.h>
#include <assert.h>
#include <inttypes.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "picoquic_internal.h"
#include "picoquic_bbr.h"

enum { N=8, B=8, F=4, START=1100000, PERIOD=300000 };
#ifdef LARGE_STUDY
enum { SIZE=125000, K=30, AIR_SCALE=4, SLOW_PERIOD=450000 };
#else
enum { SIZE=10000, K=12, AIR_SCALE=1, SLOW_PERIOD=PERIOD };
#endif
enum { FIFO, RR, B2, B4, B8, SP, WRR, FC, WFQ, SRPT, EDF, ADS, ADAPT, H3, GROUP,
       WRRQ, SWRR, WFQGPS, TREE, FIFOQ, MODES };
enum { QUANTUM=1220 };
#ifdef RANDOM_SIZES
enum { MIN_FRAME=25000, EXTRA=F*(SIZE-MIN_FRAME), MAX_FRAME=MIN_FRAME+EXTRA };
#define PROFILE_SUFFIX " random"
#else
enum { MAX_FRAME=SIZE };
#define PROFILE_SUFFIX ""
#endif
enum { WARM_BYTES=160000 };
static const int weight[F]={1,1,2,4};
static const char *names[] = {"FIFO","RR","Batch2","Batch4","Batch8","SP","WRR","FC","WFQ",
    "SRPT","EDF-SRPT","ADS","Adaptive","H3-mix","Group",
    "WRR-Q","SWRR","WFQ-GPS","Tree","FIFO-Q"};
static const char *airs[] = {"RR","PF","Oldest","Grant1"};
typedef struct { const char *name; int n, spread, step, low, high, gate; } Scenario;
static const Scenario cases[] = {
    {"solo",1,0,0,10,30,1}, {"sync",4,0,0,40,80,1}, {"stagger",4,8000,0,40,80,1},
    {"streams",4,8000,2000,40,80,1}, {"clean",4,8000,0,40,80,0},
    {"busy",8,8000,0,40,80,1}, {"slow",4,8000,0,10,30,1}, {"wide",4,20000,0,40,80,1},
    {"late",4,8000,0,40,80,2}, {"busy_late",8,8000,0,40,80,2}
};
typedef struct {
    uint64_t release, done, reply;
    double virtual_start;
    int size, delivered, bytes, at[K], own[K];
    unsigned char seen[MAX_FRAME];
} Frame;
typedef struct packet {
    struct packet *next;
    int ue, kind;
    uint64_t due;
    size_t len;
    uint8_t data[PICOQUIC_MAX_PACKET_SIZE];
} Packet;
typedef struct {
    picoquic_quic_t *q[2];
    picoquic_cnx_t *client;
    struct sockaddr_in addr[2];
    Frame f[B*F+1];
    Packet *head, *tail;
    int next, number[B], repolls[B];
    double history;
    uint64_t hist_time, warm_free;
} User;
static User users[N];
static uint64_t now, seed, free_at, grant_end;
static int mode, air, last;
static const Scenario *sc;
static Packet *events;
/* Keep capacity draw keys below 2000, where the arrival draws begin. */
enum { RATE_SLOTS=(START+B*SLOW_PERIOD)/5000 };
_Static_assert(2*RATE_SLOTS<=2000, "overlapping random draw keys");
static double rate[RATE_SLOTS];
static int period;
static uint8_t payload[(int)MAX_FRAME>(int)WARM_BYTES ? MAX_FRAME : WARM_BYTES];
static uint64_t origin(int b) { return START + period*b; }

/* Counter-based random inputs. No scheduler consumes another UE's wait draws. */
static double uniform(uint64_t x) {
    x += (seed+1)*UINT64_C(0x9e3779b97f4a7c15);
    x = (x^(x>>30))*UINT64_C(0xbf58476d1ce4e5b9);
    x = (x^(x>>27))*UINT64_C(0x94d049bb133111eb);
    x ^= x>>31;
    return ((x>>12)+0.5)*0x1p-52;
}
static void plan(void) {
    double z=0;
    for (int i=0; i<RATE_SLOTS; ++i) {
        double x=sqrt(-2*log(uniform(i*2)))*cos(2*M_PI*uniform(i*2+1));
        z=i ? 0.65*z+sqrt(1-0.65*0.65)*x : x;
        rate[i]=(sc->low+sc->high+(sc->high-sc->low)*erf(z/sqrt(2)))/2;
        rate[i]*=AIR_SCALE;
    }
    for (int u=0; u<sc->n; ++u) {
        User *a=users+u;
        a->f[0].release=230000;
        a->f[0].size=WARM_BYTES;
        for (int b=0; b<B; ++b) {
            int shift=u==(int)((seed+b)%sc->n) ? 0 : (int)(uniform(2000+N*b+u)*sc->spread);
            Frame *frames=&a->f[1+F*b];
#ifdef RANDOM_SIZES
            /* Disjoint draw keys. Share sizes across policies AND scenarios. */
            int cut[F+1]={0};
            cut[F]=EXTRA;
            for (int j=1;j<F;++j) {
                int x=(int)(uniform(3000+(N*b+u)*F+j)*(EXTRA+1));
                int t=j;
                while (t>1 && cut[t-1]>x) { cut[t]=cut[t-1]; --t; }
                cut[t]=x;
            }
#endif
            int total=0;
            for (int j=0; j<F; ++j) {
                frames[j].release=origin(b)+shift+sc->step*j;
#ifdef RANDOM_SIZES
                frames[j].size=MIN_FRAME+cut[j+1]-cut[j];
#else
                frames[j].size=SIZE;
#endif
                total+=frames[j].size;
            }
            assert(total==F*SIZE);
        }
    }
}
static int callback(picoquic_cnx_t *c, uint64_t id, uint8_t *data, size_t len,
                    picoquic_call_back_event_t e, void *ctx, void *stream_ctx) {
    (void)data; (void)stream_ctx;
    if (e!=picoquic_callback_stream_fin && e!=picoquic_callback_stream_data) return 0;
    assert(id%4==0 && id/4<=B*F);
    Frame *f=&((User*)ctx)->f[id/4];
    if (!c->client_mode) f->delivered+=len;
    if (e==picoquic_callback_stream_fin) {
        if (c->client_mode) f->reply=now;
        else {
            assert(f->delivered==f->size && !f->done);
            f->done=now;
            return picoquic_add_to_stream(c,id,(const uint8_t*)"A",1,1);
        }
    }
    return 0;
}
void observe_rx(picoquic_cnx_t *c, uint64_t id, uint64_t offset, size_t len) {
    if (c->client_mode || !id) return;
    assert(id%4==0 && id/4<=B*F);
    Frame *f=&((User*)c->callback_ctx)->f[id/4];
    assert(now>=f->release && offset+len<=(size_t)f->size);
    int before=f->bytes;
    for (size_t i=offset; i<offset+len; ++i)
        if (!f->seen[i]) { f->seen[i]=1; ++f->bytes; }
    int b=(id/4-1)/F;
    for (int k=0; k<K; ++k) {
        if (now<=origin(b)+5000*(k+1)) f->at[k]+=f->bytes-before;
        if (now<=((User*)c->callback_ctx)->f[1+F*b].release+5000*(k+1))
            f->own[k]+=f->bytes-before;
    }
}

/* At an arrival, solve sum(clamp((V-start_i)*w_i,0,size_i)) = new bytes
 * served since the batch began. A deleted stream has already sent all data.
 * Tags use the QUIC new-data service clock, not ACK or radio deliveries. */
static double virtual_time(User *a, int i) {
    int j=(i-1)%F, base=i-j, served=0, total=0;
    double active_weight=0, weighted_start=0, end[F], max_end=0;
    for (int t=0;t<j;++t) {
        picoquic_stream_head_t *s=picoquic_find_stream(a->client,4*(base+t));
        int size=a->f[base+t].size;
        total+=size;
        served+=s ? (int)s->sent_offset : size;
        double start=a->f[base+t].virtual_start;
        active_weight+=weight[t];
        weighted_start+=start*weight[t];
        end[t]=start+(double)size/weight[t];
        max_end=fmax(max_end,end[t]);
    }
    if (served==total) return max_end;
    for (;;) {
        assert(active_weight>0);
        double v=(served+weighted_start)/active_weight;
        int t=0;
        while (t<j && end[t]>=v) ++t;
        if (t==j) return v;
        active_weight-=weight[t];
        weighted_start-=a->f[base+t].virtual_start*weight[t];
        served-=a->f[base+t].size;
        end[t]=INFINITY;
    }
}

/* Smaller key first. Fixed stream classes allow a fair comparison on identical
 * frame sizes. Batch policies count full-sized equivalent STREAM payloads. */
static double score(picoquic_cnx_t *c, picoquic_stream_head_t *s) {
    User *a=c->callback_ctx;
    int i=s->stream_id/4, j=(i-1)%F;
    int sent=(int)s->sent_offset, rem=a->f[i].size-sent;
    picoquic_path_t *p=c->path[0];
    double rtt=fmax(1,p->smoothed_rtt), pace=fmax(1,p->pacing.rate);
    Frame *f=a->f+i;
    switch (mode) {
    case WRRQ: return (sent/(QUANTUM*weight[j]))*F+j;
    case SWRR: {
        /* One token at a time, distributed across eight positions.
         * S1 S4 S3 S4 S2 S4 S3 S4. Only eligible streams compete. */
        static const int first[F]={0,4,2,1};
        return first[j]+(sent/QUANTUM)*(8/weight[j]);
    }
    case WFQGPS:
        if (sent%QUANTUM) return -1; /* finish the selected logical chunk */
        return f->virtual_start+(double)(sent+(rem<QUANTUM ? rem : QUANTUM))/weight[j];
    case TREE:
        /* S1 is parent of S2..S4. When it is ineligible, weighted
         * round robin among the eligible children uses weights 1:2:4. */
        return j==0 ? -1 : (sent/(QUANTUM*weight[j]))*F+j;
    case B2: case B4: case B8: return (sent/(1220*(2<<(mode-B2))))*F+j;
    case WRR: return (sent/(1220*weight[j]))*F+j;
    case FC: return sent;
    case WFQ: return (sent+fmin(1220,rem))/weight[j];
    case SRPT: return rem;
    case EDF: return (double)f->release*(MAX_FRAME+1)+rem;
    case ADS: {
        double slack=15000-(double)(now-f->release)-rtt/2-rem*1e6/pace;
        double time_weight=slack>0 ? slack/15000 : 1e5+fmin(1,-slack/15000);
        return (0.5*time_weight+0.25)*rem/f->size;
    }
    case ADAPT: return 1.25*8*p->cwin/rtt>8.0*SIZE*F/15000 ?
                       (double)s->last_time_data_sent : -j;
    case H3: return j<2 ? j : 2.0+s->last_time_data_sent;
    case GROUP: {
        int base=i-j, g=j/2, total=0;
        for (int t=base+2*g;t<base+2*g+2;++t) {
            picoquic_stream_head_t *x=picoquic_find_stream(c,4*t);
            if (x) total+=x->sent_offset;
            else if (t<a->next) total+=a->f[t].size;
        }
        return total/(g ? 1.0 : 2.0)*10+j;
    }
    default: abort();
    }
}
/* Return 2 to keep picoquic's unmodified first-eligible selection. */
int rank_stream(picoquic_cnx_t *c, picoquic_stream_head_t *s, picoquic_stream_head_t *best) {
    if (mode<=RR || mode==SP || mode==FIFOQ || !c->client_mode || !s->stream_id) return 2;
    if (!best) return 1;
    double left=score(c,s), right=score(c,best);
    return left<right || (left==right && s->stream_id<best->stream_id);
}
static void init(User *a, int u, const char *cert, const char *key) {
    for (int side=0; side<2; ++side) {
        a->addr[side]=(struct sockaddr_in){.sin_family=AF_INET,.sin_port=htons(11000+2*u+side),
            .sin_addr.s_addr=htonl(0x0a000001+2*u+side)};
        picoquic_quic_t *q=picoquic_create(2,side?cert:NULL,side?key:NULL,NULL,"lab",
            callback,a,NULL,NULL,NULL,now,&now,NULL,NULL,0);
        assert(q);
        a->q[side]=q;
        q->use_predictable_random=1;
        picoquic_set_random_initial(q,0);
        picoquic_set_default_congestion_algorithm(q,picoquic_bbr_algorithm);
        picoquic_set_default_pmtud_policy(q,picoquic_pmtud_blocked);
        picoquic_set_default_priority(q,mode==RR ? 10 : 9);
        if (!side) picoquic_set_null_verifier(q); /* isolated in-memory TLS test peer */
        assert(!picoquic_set_default_tp_value(q,picoquic_tp_initial_max_stream_data_bidi_remote,524288));
        assert(!picoquic_set_default_tp_value(q,picoquic_tp_initial_max_data,8388608));
    }
    a->client=picoquic_create_cnx(a->q[0],picoquic_null_connection_id,picoquic_null_connection_id,
        (struct sockaddr*)&a->addr[1],now,0,"localhost","lab",1);
    assert(a->client && !picoquic_start_client_cnx(a->client));
}
enum { TO_CLIENT, TO_QUEUE, TO_SERVER };
static void schedule(Packet *p, int kind, uint64_t due) {
    Packet **q=&events;
    p->kind=kind; p->due=due;
    while (*q && (*q)->due<=due) q=&(*q)->next;
    p->next=*q; *q=p;
}
static void deliver(void) {
    Packet *p=events;
    events=p->next;
    User *a=users+p->ue;
    if (p->kind==TO_QUEUE) {
        p->next=NULL;
        if (a->tail) a->tail->next=p;
        else a->head=p;
        a->tail=p;
    } else {
        int side=p->kind==TO_SERVER;
        assert(!picoquic_incoming_packet(a->q[side],p->data,p->len,
            (struct sockaddr*)&a->addr[!side],(struct sockaddr*)&a->addr[side],0,0,now));
        free(p);
    }
}
static void send_one(int u,int side) {
    User *a=users+u;
    Packet *p=malloc(sizeof(*p)); assert(p);
    p->ue=u;
    struct sockaddr_storage to={0}, from={0};
    int ifindex=0;
    assert(!picoquic_prepare_next_packet(a->q[side],now,p->data,sizeof(p->data),&p->len,
                                         &to,&from,&ifindex,NULL,NULL));
    if (!p->len) { free(p); return; }
    if (side) schedule(p,TO_CLIENT,now+50);
    else if (now<START) {
        /* Identical independent preconditioning for all peers, 20 Mbps. */
        a->warm_free=(a->warm_free>now?a->warm_free:now)+((p->len+28)*8+19)/20;
        schedule(p,TO_SERVER,a->warm_free+50);
    } else {
        int b=(now-START)/period;
        assert(b<B);
        uint64_t idx=++a->number[b], wait=0;
        uint64_t x=1000000+((b*N+u)*UINT64_C(1000000)+idx)*128;
        while (uniform(x+wait)<sc->gate*0.1) ++wait;
        schedule(p,TO_QUEUE,now+wait*(sc->gate==2 ? 8000 : 5000));
    }
}
static uint64_t finish(uint64_t t, double bits) {
    for (;;) {
        int i=t/5000;
        assert(i<RATE_SLOTS);
        uint64_t end=5000*(i+1);
        double available=rate[i]*(end-t);
        if (bits<=available) return t+(uint64_t)ceil(bits/rate[i]);
        bits-=available; t=end;
    }
}
static int choose(void) {
    if (air==3 && now<grant_end && users[last].head) return last;
    int win=-1;
    double best=0;
    for (int k=1; k<=sc->n; ++k) {
        int u=(last+k)%sc->n;
        User *a=users+u;
        if (!a->head) continue;
        double cost=0;
        if (air==1) cost=a->history*exp(-(double)(now-a->hist_time)/20000);
        if (air==2) {
            int b=(now-START)/period;
            /* Rotate the tie-break once per batch, never per packet. */
            cost=a->f[1+F*b].release*N+(u+seed+b)%sc->n;
        }
        if (win<0 || cost<best) { best=cost; win=u; }
    }
    return win;
}
static void transmit(int u) {
    if (air==3 && (last!=u || now>=grant_end)) grant_end=now+1000;
    last=u;
    User *a=users+u;
    Packet *p=a->head;
    a->head=p->next;
    if (!a->head) a->tail=NULL;
    a->history=a->history*exp(-(double)(now-a->hist_time)/20000)+p->len+28;
    a->hist_time=now;
    free_at=finish(now,8*(p->len+28));
    schedule(p,TO_SERVER,free_at+50);
}
static void simulate(const char *cert, const char *key) {
    plan();
    last=(int)(seed%sc->n);
    for (int u=0;u<sc->n;++u) init(users+u,u,cert,key);
    extern void picoquic_public_random_seed_64(uint64_t, int);
    picoquic_public_random_seed_64(seed,1);
    uint64_t stop=origin(B)-1000, loops=0;
    while (now<stop) {
        assert(++loops<5000000);
        while (events && events->due<=now) deliver();
        uint64_t next=stop;
        for (int u=0; u<sc->n; ++u) {
            User *a=users+u;
            while (a->next<=B*F && a->f[a->next].release<=now) {
                int i=a->next++;
                assert(picoquic_get_cnx_state(a->client)==picoquic_state_ready);
                assert(a->client->congestion_alg==picoquic_bbr_algorithm);
                if (i && (i-1)%F==0) {
                    assert(a->f[i-1].reply && a->f[i-1].reply<origin((i-1)/F));
                    assert(!a->head);
                }
                int size=a->f[i].size;
                if (i && mode>=WRRQ) {
                    if (mode==WFQGPS) a->f[i].virtual_start=virtual_time(a,i);
                    /* Queue all chunks at the same timestamp; picoquic can
                     * split a chunk but cannot overrun its send queue node. */
                    for (int off=0;off<size;off+=QUANTUM) {
                        int len=size-off<QUANTUM ? size-off : QUANTUM;
                        assert(!picoquic_add_to_stream(a->client,4*i,payload+off,len,off+len==size));
                    }
                } else {
                    assert(!picoquic_add_to_stream(a->client,4*i,payload,size,1));
                }
                if (i && mode==SP)
                    assert(!picoquic_set_stream_priority(a->client,4*i,15-2*((i-1)%F)));
            }
            if (a->next<=B*F && a->f[a->next].release<next) next=a->f[a->next].release;
            for (int side=0;side<2;++side) {
                uint64_t wake=picoquic_get_next_wake_time(a->q[side],now);
                if (wake<=now) {
                    send_one(u,side);
                    wake=picoquic_get_next_wake_time(a->q[side],now);
                }
                /* No packets in flight to trigger an ACK wakeup, but new data
                 * remains. Re-poll without bypassing pacing or changing cwnd. */
                if (!side && now>=START && wake>now+20000 &&
                    !a->client->path[0]->bytes_in_transit &&
                    picoquic_find_ready_stream(a->client)) {
                    ++a->repolls[(now-START)/period];
                    wake=now+2000;
                    picoquic_reinsert_by_wake_time(a->q[side],a->client,wake);
                }
                if (wake<next) next=wake;
            }
        }
        while (events && events->due<=now) deliver();
        if (free_at<=now) {
            int u=choose();
            if (u>=0) transmit(u);
        }
        if (free_at>now && free_at<next) next=free_at;
        if (events && events->due<next) next=events->due;
        now=next>now ? next : now+1;
    }
    for (int b=0;b<B;++b) {
        for (int u=0;u<sc->n;++u) {
            Frame *f=users[u].f+1+b*F;
            printf("%s,%s,%s,%lu,%d,%d,%lu",sc->name,airs[air],names[mode],seed,b,u,f->release-origin(b));
            for (int j=0;j<F;++j) {
                if (f[j].bytes!=f[j].size || !f[j].reply || f[j].reply>=origin(b+1)) {
                    fprintf(stderr,"%s %s %s seed %lu batch %d ue %d stream %d start %lu unique %d done %lu reply %lu\n",
                        sc->name,airs[air],names[mode],seed,b,u,j,f[j].release,f[j].bytes,f[j].done,f[j].reply);
                    exit(1);
                }
                assert(f[j].done>=f[j].release);
                printf(",%lu",f[j].done-origin(b));
            }
            for (int k=0;k<K;++k) {
                int total=0;
                for (int j=0;j<F;++j) {
                    assert(f[j].done>origin(b)+(k+1)*5000 || f[j].at[k]==f[j].size);
                    total+=f[j].at[k];
                }
                printf(",%d",total);
            }
            for (int k=0;k<K;++k) {
                int total=0;
                for (int j=0;j<F;++j) total+=f[j].own[k];
                printf(",%d",total);
            }
#ifdef LARGE_STUDY
            /* Keep the split across streams for the focal 50 ms budget. */
            for (int j=0;j<F;++j) printf(",%d",f[j].own[50/5-1]);
#endif
#ifdef RANDOM_SIZES
            for (int j=0;j<F;++j) printf(",%d",f[j].size);
#endif
            printf(",%d\n",users[u].repolls[b]);
        }
    }
    for (int u=0;u<sc->n;++u) for (int side=0;side<2;++side) picoquic_free(users[u].q[side]);
    while (events) { Packet *next=events->next; free(events); events=next; }
}
int main(int argc,char **argv) {
    if (argc==2 && !strcmp(argv[1],"--profile")) {
        printf("%d %d %d %d %d%s\n", SIZE,AIR_SCALE,K,PERIOD,SLOW_PERIOD,PROFILE_SUFFIX);
        return 0;
    }
    if (argc!=7) return 2;
    int case_id=atoi(argv[3]);
    mode=atoi(argv[4]); air=atoi(argv[5]); seed=strtoul(argv[6],NULL,10);
    assert(case_id>=0 && case_id<(int)(sizeof(cases)/sizeof(*cases)));
    assert(mode>=0 && mode<MODES && air>=0 && air<4);
    sc=cases+case_id;
    period=!strcmp(sc->name,"slow") ? SLOW_PERIOD : PERIOD;
    simulate(argv[1],argv[2]);
    return 0;
}
