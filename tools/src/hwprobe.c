#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>
#include <dirent.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/fb.h>
#include <linux/input.h>

static void probe_fb(void)
{
    int fd = open("/dev/fb0", O_RDWR);
    if (fd < 0) {
        perror("open /dev/fb0");
        return;
    }
    ioctl(fd, FBIOBLANK, FB_BLANK_UNBLANK);
    struct fb_var_screeninfo vinfo;
    struct fb_fix_screeninfo finfo;
    if (ioctl(fd, FBIOGET_VSCREENINFO, &vinfo) < 0 || ioctl(fd, FBIOGET_FSCREENINFO, &finfo) < 0) {
        perror("fb ioctl");
        close(fd);
        return;
    }
    printf("FB id=%s smem_len=%u line_length=%u\n", finfo.id, finfo.smem_len, finfo.line_length);
    printf("FB xres=%u yres=%u xvirt=%u yvirt=%u bpp=%u\n",
           vinfo.xres, vinfo.yres, vinfo.xres_virtual, vinfo.yres_virtual, vinfo.bits_per_pixel);
    printf("FB rgba: R(%u,%u) G(%u,%u) B(%u,%u) A(%u,%u)\n",
           vinfo.red.offset, vinfo.red.length,
           vinfo.green.offset, vinfo.green.length,
           vinfo.blue.offset, vinfo.blue.length,
           vinfo.transp.offset, vinfo.transp.length);

    uint8_t *fb = mmap(NULL, finfo.smem_len, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (fb == MAP_FAILED) {
        perror("mmap fb0");
        close(fd);
        return;
    }
    uint32_t y, x;
    for (y = 0; y < vinfo.yres; y++) {
        uint8_t r = 0, g = 0, b = 0;
        if (y < vinfo.yres / 3) r = 255;
        else if (y < (vinfo.yres * 2) / 3) g = 255;
        else b = 255;
        uint8_t *row = fb + y * finfo.line_length;
        for (x = 0; x < vinfo.xres; x++) {
            if (vinfo.bits_per_pixel == 16) {
                uint16_t px = ((r >> 3) << vinfo.red.offset) |
                              ((g >> 2) << vinfo.green.offset) |
                              ((b >> 3) << vinfo.blue.offset);
                ((uint16_t *)row)[x] = px;
            } else if (vinfo.bits_per_pixel == 32) {
                uint32_t px = (r << vinfo.red.offset) |
                              (g << vinfo.green.offset) |
                              (b << vinfo.blue.offset) |
                              (0xffu << vinfo.transp.offset);
                ((uint32_t *)row)[x] = px;
            } else if (vinfo.bits_per_pixel == 24) {
                row[x * 3 + (vinfo.blue.offset / 8)] = b;
                row[x * 3 + (vinfo.green.offset / 8)] = g;
                row[x * 3 + (vinfo.red.offset / 8)] = r;
            }
        }
    }
    vinfo.xoffset = 0;
    vinfo.yoffset = 0;
    vinfo.activate |= FB_ACTIVATE_NOW | FB_ACTIVATE_FORCE;
    if (ioctl(fd, FBIOPAN_DISPLAY, &vinfo) < 0)
        perror("FBIOPAN_DISPLAY");
    else
        printf("FBIOPAN_DISPLAY ok\n");
    munmap(fb, finfo.smem_len);
    close(fd);
}

static void probe_input(void)
{
    DIR *d = opendir("/dev/input");
    if (!d) {
        perror("opendir /dev/input");
        return;
    }
    struct dirent *de;
    while ((de = readdir(d)) != NULL) {
        if (strncmp(de->d_name, "event", 5) != 0) continue;
        char path[280], name[128] = "unknown";
        snprintf(path, sizeof(path), "/dev/input/%s", de->d_name);
        int fd = open(path, O_RDONLY);
        if (fd < 0) continue;
        ioctl(fd, EVIOCGNAME(sizeof(name)), name);
        unsigned long evbits[2] = {0};
        ioctl(fd, EVIOCGBIT(0, sizeof(evbits)), evbits);
        printf("INPUT %s: name='%s' evbits=0x%lx\n", path, name, evbits[0]);
        close(fd);
    }
    closedir(d);
}

int main(void)
{
    probe_fb();
    probe_input();
    return 0;
}
