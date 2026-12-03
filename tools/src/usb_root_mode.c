#include <fcntl.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

static const uint8_t *glyph5x7(char c)
{
    static const uint8_t sp[5] = {0x00, 0x00, 0x00, 0x00, 0x00};
    static const uint8_t co[5] = {0x00, 0x36, 0x36, 0x00, 0x00};
    static const uint8_t ex[5] = {0x00, 0x00, 0x5F, 0x00, 0x00};
    static const uint8_t alpha[26][5] = {
        {0x7E, 0x11, 0x11, 0x11, 0x7E},
        {0x7F, 0x49, 0x49, 0x49, 0x36},
        {0x3E, 0x41, 0x41, 0x41, 0x22},
        {0x7F, 0x41, 0x41, 0x22, 0x1C},
        {0x7F, 0x49, 0x49, 0x49, 0x41},
        {0x7F, 0x09, 0x09, 0x09, 0x01},
        {0x3E, 0x41, 0x49, 0x49, 0x7A},
        {0x7F, 0x08, 0x08, 0x08, 0x7F},
        {0x00, 0x41, 0x7F, 0x41, 0x00},
        {0x20, 0x40, 0x41, 0x3F, 0x01},
        {0x7F, 0x08, 0x14, 0x22, 0x41},
        {0x7F, 0x40, 0x40, 0x40, 0x40},
        {0x7F, 0x02, 0x0C, 0x02, 0x7F},
        {0x7F, 0x04, 0x08, 0x10, 0x7F},
        {0x3E, 0x41, 0x41, 0x41, 0x3E},
        {0x7F, 0x09, 0x09, 0x09, 0x06},
        {0x3E, 0x41, 0x51, 0x21, 0x5E},
        {0x7F, 0x09, 0x19, 0x29, 0x46},
        {0x46, 0x49, 0x49, 0x49, 0x31},
        {0x01, 0x01, 0x7F, 0x01, 0x01},
        {0x3F, 0x40, 0x40, 0x40, 0x3F},
        {0x1F, 0x20, 0x40, 0x20, 0x1F},
        {0x3F, 0x40, 0x38, 0x40, 0x3F},
        {0x63, 0x14, 0x08, 0x14, 0x63},
        {0x07, 0x08, 0x70, 0x08, 0x07},
        {0x61, 0x51, 0x49, 0x45, 0x43},
    };
    if (c >= 'a' && c <= 'z')
        c = (char)(c - 'a' + 'A');
    if (c >= 'A' && c <= 'Z')
        return alpha[c - 'A'];
    if (c == ':')
        return co;
    if (c == '!')
        return ex;
    return sp;
}

static void fb_draw_rect(uint8_t *base, const struct fb_fix_screeninfo *fi,
                         const struct fb_var_screeninfo *vi,
                         unsigned x, unsigned y, unsigned w, unsigned h, uint16_t color)
{
    for (unsigned yy = y; yy < y + h && yy < vi->yres; yy++) {
        uint16_t *row = (uint16_t *)(base + yy * fi->line_length);
        for (unsigned xx = x; xx < x + w && xx < vi->xres; xx++)
            row[xx] = color;
    }
}

static void fb_draw_str(uint8_t *base, const struct fb_fix_screeninfo *fi,
                        const struct fb_var_screeninfo *vi,
                        unsigned x, unsigned y, const char *s, uint16_t color, unsigned scale)
{
    while (*s) {
        const uint8_t *g = glyph5x7(*s);
        for (unsigned col = 0; col < 5; col++) {
            uint8_t bits = g[col];
            for (unsigned row = 0; row < 7; row++) {
                if (bits & (1u << row))
                    fb_draw_rect(base, fi, vi, x + col * scale, y + row * scale, scale, scale, color);
            }
        }
        x += 6 * scale;
        s++;
    }
}

static void render_screen(int fb_fd, uint8_t *fb_mem,
                          const struct fb_fix_screeninfo *fi,
                          struct fb_var_screeninfo *vi, const char *warn)
{
    uint8_t *base = fb_mem;
    fb_draw_rect(base, fi, vi, 0, 0, vi->xres, vi->yres, 0x0000);
    fb_draw_rect(base, fi, vi, 0, 0, vi->xres, 38, 0x18E3);
    fb_draw_str(base, fi, vi, 12, 12, "ROCKBOX USB MODE", 0xFFFF, 2);
    fb_draw_str(base, fi, vi, 12, 68, "ROOT EXPOSED", 0x07E0, 2);
    fb_draw_str(base, fi, vi, 12, 102, "DRIVE: RBROOT", 0xFFFF, 2);
    fb_draw_str(base, fi, vi, 12, 152, "EJECT ON PC BEFORE", 0xC618, 2);
    fb_draw_str(base, fi, vi, 12, 174, "EXITING THIS SCREEN", 0xC618, 2);
    fb_draw_str(base, fi, vi, 12, 224, "PRESS BACK OR OK", 0xFFE0, 2);
    if (warn)
        fb_draw_str(base, fi, vi, 12, 268, warn, 0xF800, 2);
    vi->xoffset = 0;
    vi->yoffset = 0;
    vi->activate = FB_ACTIVATE_NOW | FB_ACTIVATE_FORCE;
    ioctl(fb_fd, FBIOPAN_DISPLAY, vi);
}

static void set_unblank(int fb_fd)
{
    ioctl(fb_fd, FBIOBLANK, FB_BLANK_UNBLANK);
    int bfd = open("/sys/class/leds/lcd-backlight/brightness", O_WRONLY);
    if (bfd >= 0) {
        write(bfd, "160\n", 4);
        close(bfd);
    }
}

static int is_exit_key(int code)
{
    return code == KEY_BACKSPACE || code == KEY_END ||
           code == KEY_OK || code == KEY_ENTER || code == KEY_KPENTER;
}

int main(void)
{
    int st = system("/sbin/expose_root.sh");
    if (!WIFEXITED(st) || WEXITSTATUS(st) != 0) {
        system("/sbin/unexpose_root.sh");
        return 1;
    }

    int fb_fd = open("/dev/graphics/fb0", O_RDWR);
    if (fb_fd < 0)
        fb_fd = open("/dev/fb0", O_RDWR);
    struct fb_fix_screeninfo fi;
    struct fb_var_screeninfo vi;
    uint8_t *fb_mem = MAP_FAILED;
    if (fb_fd >= 0 && ioctl(fb_fd, FBIOGET_FSCREENINFO, &fi) >= 0 &&
        ioctl(fb_fd, FBIOGET_VSCREENINFO, &vi) >= 0) {
        fb_mem = mmap(NULL, fi.smem_len, PROT_READ | PROT_WRITE, MAP_SHARED, fb_fd, 0);
        if (fb_mem != MAP_FAILED) {
            set_unblank(fb_fd);
            render_screen(fb_fd, fb_mem, &fi, &vi, NULL);
        }
    }

    struct pollfd pfds[16];
    int nfds = 0;
    for (int i = 0; i < 16; i++) {
        char path[32];
        snprintf(path, sizeof(path), "/dev/input/event%d", i);
        int fd = open(path, O_RDONLY | O_NONBLOCK);
        if (fd >= 0) {
            struct input_event ev;
            while (read(fd, &ev, sizeof(ev)) == (ssize_t)sizeof(ev))
                ;
            pfds[nfds].fd = fd;
            pfds[nfds].events = POLLIN;
            pfds[nfds].revents = 0;
            nfds++;
        }
    }

    while (1) {
        if (nfds == 0) {
            usleep(200000);
            continue;
        }
        if (poll(pfds, nfds, 1000) <= 0)
            continue;
        for (int i = 0; i < nfds; i++) {
            if (!(pfds[i].revents & POLLIN))
                continue;
            struct input_event ev;
            while (read(pfds[i].fd, &ev, sizeof(ev)) == (ssize_t)sizeof(ev)) {
                if (ev.type == EV_KEY && ev.value == 0 && is_exit_key(ev.code)) {
                    int ust = system("/sbin/unexpose_root.sh");
                    if (WIFEXITED(ust) && WEXITSTATUS(ust) == 0)
                        goto out;
                    if (fb_mem != MAP_FAILED)
                        render_screen(fb_fd, fb_mem, &fi, &vi, "EJECT ON PC FIRST!");
                }
            }
        }
    }

out:
    for (int i = 0; i < nfds; i++)
        close(pfds[i].fd);
    if (fb_mem != MAP_FAILED)
        munmap(fb_mem, fi.smem_len);
    if (fb_fd >= 0)
        close(fb_fd);
    return 0;
}
