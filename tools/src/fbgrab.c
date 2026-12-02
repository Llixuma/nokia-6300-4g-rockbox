#include <fcntl.h>
#include <linux/fb.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    const char *out = argc > 1 ? argv[1] : "/cache/fb.raw";
    int fd = open("/dev/graphics/fb0", O_RDONLY);
    if (fd < 0)
        fd = open("/dev/fb0", O_RDONLY);
    if (fd < 0)
        return 1;
    struct fb_fix_screeninfo fi;
    struct fb_var_screeninfo vi;
    if (ioctl(fd, FBIOGET_FSCREENINFO, &fi) < 0 || ioctl(fd, FBIOGET_VSCREENINFO, &vi) < 0)
        return 2;
    uint8_t *m = mmap(NULL, fi.smem_len, PROT_READ, MAP_SHARED, fd, 0);
    if (m == MAP_FAILED)
        return 3;
    int out_fd = open(out, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (out_fd < 0)
        return 4;
    size_t row_bytes = vi.xres * (vi.bits_per_pixel / 8);
    uint8_t *base = m + vi.yoffset * fi.line_length;
    for (unsigned y = 0; y < vi.yres; y++)
        write(out_fd, base + y * fi.line_length, row_bytes);
    close(out_fd);
    munmap(m, fi.smem_len);
    close(fd);
    return 0;
}
