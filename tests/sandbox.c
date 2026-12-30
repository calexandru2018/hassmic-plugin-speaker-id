/* Launch the unmodified static PC program under hassmic's development filter.
 * See src/tools/plugrun.c in the hassmic commit named by sdk/VERSION (MIT,
 * sdk/LICENSE). Only the broker's existing fd 3 is needed by this test. */
#include <errno.h>
#include <linux/seccomp.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>
#include "plugfilter.h"

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    char *args[] = {argv[1], NULL}, *env[] = {NULL};
    uintptr_t values[] = {
        [PLUGFILTER_PID] = getpid(), [PLUGFILTER_EXEC_PATH] = (uintptr_t)argv[1],
        [PLUGFILTER_EXEC_ARGV] = (uintptr_t)args, [PLUGFILTER_EXEC_ENVP] = (uintptr_t)env
    };
    struct sock_filter code[sizeof plugfilter_prog / sizeof *plugfilter_prog];
    struct sock_fprog filter = {sizeof code / sizeof *code, code};
    memcpy(code, plugfilter_prog, sizeof code);
    for (size_t i = 0; i < sizeof plugfilter_patches / sizeof *plugfilter_patches; ++i) {
        struct plugfilter_patch p = plugfilter_patches[i];
        code[p.at].k = (uint64_t)values[p.what] >> (32 * p.half);
    }
    /* Fail even on calls whose caller ignores EPERM. Preserve ENOSYS probes. */
    for (size_t i = 0; i < filter.len; ++i)
        if (code[i].code == (BPF_RET | BPF_K) && code[i].k == (SECCOMP_RET_ERRNO | EPERM))
            code[i].k = SECCOMP_RET_TRAP;

    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) ||
        prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, &filter)) {
        perror("install seccomp");
        return 2;
    }
    if (!strcmp(argv[1], "--probe")) {
        syscall(SYS_getppid);   /* deliberately absent from filter.def */
        return 1;
    }
    execve(args[0], args, env);
    return 2;
}
