#include <stdint.h>
#include <stddef.h>

extern void *dlopen(const char *filename, int flag);
extern void *dlsym(void *handle, const char *symbol);
extern int open(const char *path, int flags, ...);
extern int close(int fd);
extern int ioctl(int fd, unsigned long req, ...);
extern void *mmap(void *addr, size_t len, int prot, int flags, int fd, long offset);
extern int munmap(void *addr, size_t len);
extern void *malloc(size_t sz);
extern void free(void *p);
extern void *memset(void *s, int c, size_t n);
extern void exit(int status);
extern int usleep(unsigned int usec);
extern long read(int fd, void *buf, size_t count);
extern long write(int fd, const void *buf, size_t count);
extern int rename(const char *oldp, const char *newp);
extern int unlink(const char *pathname);
extern void *signal(int signum, void *handler);
extern int fsync(int fd);
extern void sync(void);

__attribute__((naked)) void _start(void)
{
    __asm__ volatile(
        "ldr r0, [sp]\n"
        "add r1, sp, #4\n"
        "bl main\n"
        "bl exit\n"
    );
}

typedef struct {
    uint32_t camera_handle;
    void **ops;
} cam_vtbl_t;

typedef struct {
    uint32_t len;
    uint32_t offset;
    int32_t offset_x;
    int32_t offset_y;
    int32_t stride;
    int32_t scanline;
    int32_t width;
    int32_t height;
} plane_info_t;

typedef struct {
    uint32_t num_planes;
    plane_info_t mp[8];
    uint32_t frame_len;
} frame_len_offset_t;

typedef int (*map_ops_fn)(uint32_t buf_idx, int32_t plane_idx, int fd, size_t size, void *userdata);
typedef int (*unmap_ops_fn)(uint32_t buf_idx, int32_t plane_idx, void *userdata);

typedef struct {
    map_ops_fn map_ops;
    unmap_ops_fn unmap_ops;
    void *userdata;
} map_unmap_ops_t;

typedef struct {
    void *user_data;
    int (*get_bufs)(frame_len_offset_t *offset, uint8_t *num_bufs, uint8_t **initial_reg_flag, void **bufs, map_unmap_ops_t *ops_tbl, void *user_data);
    int (*put_bufs)(map_unmap_ops_t *ops_tbl, void *user_data);
    int (*invalidate_buf)(uint32_t index, void *user_data);
    int (*clean_invalidate_buf)(uint32_t index, void *user_data);
} mem_vtbl_t;

typedef struct {
    void *stream_info;
    uint32_t pad[3];
    mem_vtbl_t mem_vtbl;
    void *stream_cb;
    void *userdata;
} stream_cfg_t;

typedef struct {
    uint32_t camera_handle;
    uint32_t ch_id;
    uint32_t num_bufs;
    void *bufs[8];
} super_buf_t;

struct ion_alloc_data {
    uint32_t len;
    uint32_t align;
    uint32_t heap_id_mask;
    uint32_t flags;
    int32_t handle;
};

struct ion_fd_data {
    int32_t handle;
    int fd;
};

#define ION_IOC_ALLOC 0xc0144900UL
#define ION_IOC_SHARE 0xc0084904UL

#define SRC_W 640
#define SRC_H 480
#define PREV_W 240
#define PREV_H 320
#define SNAP_W 480
#define SNAP_H 640

static cam_vtbl_t *g_v = 0;
static uint32_t g_ch = 0;
static int g_ion_fd = -1;
static volatile int g_running = 1;
static uint16_t g_prev[PREV_W * PREV_H];
static uint8_t g_bmp[54 + SNAP_W * SNAP_H * 3];

static struct {
    int fd;
    void *ptr;
    uint32_t len;
    int32_t ion_handle;
} g_bufs[8];
static uint8_t g_num_bufs = 4;

static void on_sig(int sig)
{
    (void)sig;
    g_running = 0;
}

static inline uint8_t clamp_u8(int v)
{
    if (v < 0) return 0;
    if (v > 255) return 255;
    return (uint8_t)v;
}

static inline void yuv_to_rgb(int y, int u, int v, uint8_t *r, uint8_t *g, uint8_t *b)
{
    int c = y - 16;
    int d = u - 128;
    int e = v - 128;
    if (c < 0) c = 0;
    *r = clamp_u8((298 * c + 409 * e + 128) >> 8);
    *g = clamp_u8((298 * c - 100 * d - 208 * e + 128) >> 8);
    *b = clamp_u8((298 * c + 516 * d + 128) >> 8);
}

static void write_full(int fd, const void *buf, size_t len)
{
    const uint8_t *p = (const uint8_t *)buf;
    size_t off = 0;
    while (off < len) {
        long w = write(fd, p + off, len - off);
        if (w <= 0) break;
        off += (size_t)w;
    }
}

static void save_bmp(const uint8_t *yuv, const char *path)
{
    const uint8_t *y_p = yuv;
    const uint8_t *uv_p = yuv + SRC_W * SRC_H;
    uint32_t row_bytes = SNAP_W * 3;
    uint32_t img_bytes = row_bytes * SNAP_H;
    uint32_t file_size = 54 + img_bytes;

    memset(g_bmp, 0, 54);
    g_bmp[0] = 'B';
    g_bmp[1] = 'M';
    g_bmp[2] = (uint8_t)(file_size & 0xff);
    g_bmp[3] = (uint8_t)((file_size >> 8) & 0xff);
    g_bmp[4] = (uint8_t)((file_size >> 16) & 0xff);
    g_bmp[5] = (uint8_t)((file_size >> 24) & 0xff);
    g_bmp[10] = 54;
    g_bmp[14] = 40;
    g_bmp[18] = (uint8_t)(SNAP_W & 0xff);
    g_bmp[19] = (uint8_t)((SNAP_W >> 8) & 0xff);
    g_bmp[22] = (uint8_t)(SNAP_H & 0xff);
    g_bmp[23] = (uint8_t)((SNAP_H >> 8) & 0xff);
    g_bmp[26] = 1;
    g_bmp[28] = 24;
    g_bmp[34] = (uint8_t)(img_bytes & 0xff);
    g_bmp[35] = (uint8_t)((img_bytes >> 8) & 0xff);
    g_bmp[36] = (uint8_t)((img_bytes >> 16) & 0xff);
    g_bmp[37] = (uint8_t)((img_bytes >> 24) & 0xff);

    for (int dy = 0; dy < SNAP_H; dy++) {
        uint8_t *dst = g_bmp + 54 + (SNAP_H - 1 - dy) * row_bytes;
        int sx = SRC_W - 1 - dy;
        for (int dx = 0; dx < SNAP_W; dx++) {
            int sy = dx;
            int y = y_p[sy * SRC_W + sx];
            int uv_idx = (sy >> 1) * SRC_W + (sx & ~1);
            int u = uv_p[uv_idx];
            int v = uv_p[uv_idx + 1];
            uint8_t r, g, b;
            yuv_to_rgb(y, u, v, &r, &g, &b);
            dst[dx * 3 + 0] = b;
            dst[dx * 3 + 1] = g;
            dst[dx * 3 + 2] = r;
        }
    }

    int fd = open(path, 01101, 0644);
    if (fd >= 0) {
        write_full(fd, g_bmp, file_size);
        fsync(fd);
        close(fd);
        sync();
    }
}

static int alloc_ion(uint32_t len, int *out_fd, void **out_ptr, int32_t *out_handle)
{
    struct ion_alloc_data a;
    struct ion_fd_data f;
    memset(&a, 0, sizeof(a));
    a.len = (len + 4095) & ~4095U;
    a.align = 4096;
    a.heap_id_mask = (1U << 25);
    a.flags = 0;
    if (ioctl(g_ion_fd, ION_IOC_ALLOC, &a) < 0) {
        a.heap_id_mask = (1U << 0);
        if (ioctl(g_ion_fd, ION_IOC_ALLOC, &a) < 0)
            return -1;
    }
    memset(&f, 0, sizeof(f));
    f.handle = a.handle;
    if (ioctl(g_ion_fd, ION_IOC_SHARE, &f) < 0)
        return -1;
    void *p = mmap(0, a.len, 3, 1, f.fd, 0);
    if (p == (void *)-1)
        return -1;
    memset(p, 0, a.len);
    *out_fd = f.fd;
    *out_ptr = p;
    *out_handle = a.handle;
    return 0;
}

static int my_get_bufs(frame_len_offset_t *offset, uint8_t *num_bufs, uint8_t **initial_reg_flag, void **bufs, map_unmap_ops_t *ops_tbl, void *user_data)
{
    (void)user_data;
    uint32_t flen = offset->frame_len;
    if (flen == 0) flen = SRC_W * SRC_H * 3 / 2;

    uint8_t *flags = malloc(g_num_bufs);
    uint8_t *bdefs = malloc((size_t)g_num_bufs * 528);
    memset(bdefs, 0, (size_t)g_num_bufs * 528);

    for (uint8_t i = 0; i < g_num_bufs; i++) {
        flags[i] = 1;
        if (alloc_ion(flen, &g_bufs[i].fd, &g_bufs[i].ptr, &g_bufs[i].ion_handle) < 0)
            return -1;
        g_bufs[i].len = flen;
        uint8_t *bd = bdefs + (size_t)i * 528;
        *(uint32_t *)(bd + 8) = i;
        *(int8_t *)(bd + 28) = (int8_t)offset->num_planes;
        uint32_t off = 0;
        for (uint32_t p = 0; p < offset->num_planes && p < 8; p++) {
            uint8_t *pl = bd + 32 + p * 60;
            *(uint32_t *)(pl + 0) = offset->mp[p].len;
            *(uint32_t *)(pl + 4) = offset->mp[p].len;
            *(uint32_t *)(pl + 8) = (uint32_t)g_bufs[i].fd;
            *(uint32_t *)(pl + 12) = off;
            off += offset->mp[p].len;
        }
        *(void **)(bd + 512) = g_bufs[i].ptr;
        *(uint32_t *)(bd + 516) = flen;
        *(int32_t *)(bd + 520) = g_bufs[i].fd;
        if (ops_tbl && ops_tbl->map_ops)
            ops_tbl->map_ops(i, -1, g_bufs[i].fd, flen, ops_tbl->userdata);
    }
    *num_bufs = g_num_bufs;
    *initial_reg_flag = flags;
    *bufs = bdefs;
    return 0;
}

static int my_put_bufs(map_unmap_ops_t *ops_tbl, void *user_data)
{
    (void)user_data;
    for (uint8_t i = 0; i < g_num_bufs; i++) {
        if (ops_tbl && ops_tbl->unmap_ops)
            ops_tbl->unmap_ops(i, -1, ops_tbl->userdata);
        if (g_bufs[i].ptr) munmap(g_bufs[i].ptr, g_bufs[i].len);
        if (g_bufs[i].fd >= 0) close(g_bufs[i].fd);
    }
    return 0;
}

static int my_inv_buf(uint32_t index, void *user_data)
{
    (void)index;
    (void)user_data;
    return 0;
}

static void my_stream_cb(super_buf_t *frame, void *userdata)
{
    (void)userdata;
    if (!frame || frame->num_bufs == 0) return;
    uint8_t *bd = (uint8_t *)frame->bufs[0];
    uint8_t *buf = *(uint8_t **)(bd + 512);
    if (buf && g_running) {
        const uint8_t *y_p = buf;
        const uint8_t *uv_p = buf + SRC_W * SRC_H;
        for (int dy = 0; dy < PREV_H; dy++) {
            int sx = SRC_W - 1 - (dy << 1);
            uint16_t *row = g_prev + dy * PREV_W;
            for (int dx = 0; dx < PREV_W; dx++) {
                int sy = dx << 1;
                int y = y_p[sy * SRC_W + sx];
                int uv_idx = (sy >> 1) * SRC_W + (sx & ~1);
                int u = uv_p[uv_idx];
                int v = uv_p[uv_idx + 1];
                uint8_t r, g, b;
                yuv_to_rgb(y, u, v, &r, &g, &b);
                row[dx] = (uint16_t)(((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3));
            }
        }
        int pfd = open("/data/cam_preview.tmp", 01101, 0644);
        if (pfd >= 0) {
            write_full(pfd, g_prev, sizeof(g_prev));
            close(pfd);
            rename("/data/cam_preview.tmp", "/data/cam_preview.rgb565");
        }
        int rfd = open("/data/cam_snap.req", 0, 0);
        if (rfd >= 0) {
            char spath[256];
            long n = read(rfd, spath, sizeof(spath) - 1);
            close(rfd);
            unlink("/data/cam_snap.req");
            if (n > 0) {
                while (n > 0 && (spath[n - 1] == '\n' || spath[n - 1] == '\r')) n--;
                spath[n] = '\0';
                save_bmp(buf, spath);
                int dfd = open("/data/cam_snap.done", 01101, 0644);
                if (dfd >= 0) close(dfd);
            }
        }
    }
    int (*qbuf)(uint32_t, uint32_t, void *) = (int (*)(uint32_t, uint32_t, void *))g_v->ops[25];
    qbuf(g_v->camera_handle, g_ch, bd);
}

int main(void)
{
    signal(15, on_sig);
    signal(2, on_sig);

    g_ion_fd = open("/dev/ion", 2);
    if (g_ion_fd < 0) return 1;
    void *h = dlopen("libmmcamera_interface.so", 2);
    if (!h) return 1;
    int (*get_num)(void) = dlsym(h, "get_num_of_cameras");
    cam_vtbl_t *(*cam_open)(uint8_t) = dlsym(h, "camera_open");
    if (!get_num || !cam_open || get_num() <= 0) return 1;
    g_v = cam_open(0);
    if (!g_v) return 1;

    int (*qcap)(uint32_t) = (int (*)(uint32_t))g_v->ops[0];
    int (*cam_close)(uint32_t) = (int (*)(uint32_t))g_v->ops[2];
    int (*map_buf)(uint32_t, uint8_t, int, size_t) = (int (*)(uint32_t, uint8_t, int, size_t))g_v->ops[3];
    uint32_t (*add_ch)(uint32_t, void *, void *, void *) = (uint32_t (*)(uint32_t, void *, void *, void *))g_v->ops[12];
    int (*del_ch)(uint32_t, uint32_t) = (int (*)(uint32_t, uint32_t))g_v->ops[13];
    uint32_t (*add_st)(uint32_t, uint32_t) = (uint32_t (*)(uint32_t, uint32_t))g_v->ops[15];
    int (*del_st)(uint32_t, uint32_t, uint32_t) = (int (*)(uint32_t, uint32_t, uint32_t))g_v->ops[16];
    int (*cfg_st)(uint32_t, uint32_t, uint32_t, stream_cfg_t *) = (int (*)(uint32_t, uint32_t, uint32_t, stream_cfg_t *))g_v->ops[18];
    int (*map_st)(uint32_t, uint32_t, uint32_t, uint8_t, uint32_t, int32_t, int, size_t) =
        (int (*)(uint32_t, uint32_t, uint32_t, uint8_t, uint32_t, int32_t, int, size_t))g_v->ops[19];
    int (*start_ch)(uint32_t, uint32_t) = (int (*)(uint32_t, uint32_t))g_v->ops[23];
    int (*stop_ch)(uint32_t, uint32_t) = (int (*)(uint32_t, uint32_t))g_v->ops[24];

    int cap_fd, parm_fd, si_fd;
    void *cap_ptr, *parm_ptr, *si_ptr;
    int32_t cap_h, parm_h, si_h;
    if (alloc_ion(8192, &cap_fd, &cap_ptr, &cap_h) < 0) return 1;
    if (alloc_ion(65536, &parm_fd, &parm_ptr, &parm_h) < 0) return 1;
    if (alloc_ion(4096, &si_fd, &si_ptr, &si_h) < 0) return 1;

    if (map_buf(g_v->camera_handle, 0, cap_fd, 8192) < 0) return 1;
    if (qcap(g_v->camera_handle) < 0) return 1;
    if (map_buf(g_v->camera_handle, 1, parm_fd, 65536) < 0) return 1;

    g_ch = add_ch(g_v->camera_handle, 0, 0, 0);
    uint32_t st = add_st(g_v->camera_handle, g_ch);
    uint8_t *si = (uint8_t *)si_ptr;
    *(uint32_t *)(si + 4) = 1;
    *(uint32_t *)(si + 8) = 1;
    *(uint32_t *)(si + 12) = SRC_W;
    *(uint32_t *)(si + 16) = SRC_H;
    *(uint32_t *)(si + 284) = g_num_bufs;

    if (map_st(g_v->camera_handle, g_ch, st, 3, 0, -1, si_fd, 4096) < 0) return 1;

    stream_cfg_t cfg;
    memset(&cfg, 0, sizeof(cfg));
    cfg.stream_info = si;
    cfg.mem_vtbl.get_bufs = my_get_bufs;
    cfg.mem_vtbl.put_bufs = my_put_bufs;
    cfg.mem_vtbl.invalidate_buf = my_inv_buf;
    cfg.mem_vtbl.clean_invalidate_buf = my_inv_buf;
    cfg.stream_cb = my_stream_cb;

    if (cfg_st(g_v->camera_handle, g_ch, st, &cfg) < 0) return 1;
    if (start_ch(g_v->camera_handle, g_ch) < 0) return 1;

    while (g_running) usleep(50000);

    stop_ch(g_v->camera_handle, g_ch);
    del_st(g_v->camera_handle, g_ch, st);
    del_ch(g_v->camera_handle, g_ch);
    cam_close(g_v->camera_handle);
    close(g_ion_fd);
    return 0;
}
