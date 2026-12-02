#include <fcntl.h>
#include <linux/input.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void emit(int fd, uint16_t type, uint16_t code, int32_t val)
{
    struct input_event ev;
    memset(&ev, 0, sizeof(ev));
    ev.type = type;
    ev.code = code;
    ev.value = val;
    write(fd, &ev, sizeof(ev));
}

int main(int argc, char **argv)
{
    const char *dev = "/dev/input/event1";
    int fd = open(dev, O_WRONLY);
    if (fd < 0)
        return 1;
    for (int i = 1; i < argc; i++) {
        int code = atoi(argv[i]);
        emit(fd, EV_KEY, (uint16_t)code, 1);
        emit(fd, EV_SYN, SYN_REPORT, 0);
        usleep(60000);
        emit(fd, EV_KEY, (uint16_t)code, 0);
        emit(fd, EV_SYN, SYN_REPORT, 0);
        usleep(250000);
    }
    close(fd);
    return 0;
}
