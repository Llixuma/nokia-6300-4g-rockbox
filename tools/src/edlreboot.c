#include <sys/reboot.h>
#include <sys/syscall.h>
#include <unistd.h>
#include <string.h>

int main(int argc, char **argv)
{
    const char *arg = argc > 1 ? argv[1] : "edl";
    sync();
    syscall(SYS_reboot, 0xfee1dead, 672274793, 0xa1b2c3d4, arg);
    return 1;
}
