/* Frame clock for recording: once enabled, the main thread's monotonic clocks read
   base + fake_ns, which the recorder advances by exactly one frame at a time. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <time.h>
#include <unistd.h>
#include <sys/syscall.h>

long long fake_ns = -1;              /* < 0: real time */
static long long base_ns = -1;
static int (*real_cg)(clockid_t, struct timespec *);

int clock_gettime(clockid_t id, struct timespec *ts) {
    if (!real_cg) real_cg = dlsym(RTLD_NEXT, "clock_gettime");
    int r = real_cg(id, ts);
    if (r != 0 || fake_ns < 0) return r;
    if (id != CLOCK_MONOTONIC && id != CLOCK_MONOTONIC_RAW && id != CLOCK_MONOTONIC_COARSE && id != CLOCK_BOOTTIME)
        return r;
    if (syscall(SYS_gettid) != getpid()) return r;
    if (base_ns < 0) base_ns = (long long)ts->tv_sec * 1000000000LL + ts->tv_nsec;
    long long t = base_ns + fake_ns;
    ts->tv_sec = t / 1000000000LL; ts->tv_nsec = t % 1000000000LL;
    return 0;
}
