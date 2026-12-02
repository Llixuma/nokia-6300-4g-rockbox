#include <arpa/inet.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

static void reap(int s)
{
    (void)s;
    while (waitpid(-1, NULL, WNOHANG) > 0) {}
}

int main(void)
{
    signal(SIGCHLD, reap);
    int srv = socket(AF_INET6, SOCK_STREAM, 0);
    if (srv < 0) return 1;
    int one = 1, zero = 0;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    setsockopt(srv, IPPROTO_IPV6, IPV6_V6ONLY, &zero, sizeof(zero));
    struct sockaddr_in6 addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin6_family = AF_INET6;
    addr.sin6_addr = in6addr_any;
    addr.sin6_port = htons(2323);
    if (bind(srv, (struct sockaddr *)&addr, sizeof(addr)) < 0) return 1;
    if (listen(srv, 4) < 0) return 1;
    for (;;) {
        int cli = accept(srv, NULL, NULL);
        if (cli < 0) continue;
        pid_t pid = fork();
        if (pid == 0) {
            close(srv);
            dup2(cli, 0);
            dup2(cli, 1);
            dup2(cli, 2);
            close(cli);
            char *args[] = {"/bin/busybox", "sh", NULL};
            execv(args[0], args);
            _exit(127);
        }
        close(cli);
    }
}
