/* Üye 1 — Rota ve Graf: CSR graf üzerinde Binary Min-Heap ile Dijkstra ve A*.
 * Harici kütüphane kullanılmaz; yalnızca C11 standart kitaplığı + math.h.
 */
#include "engine.h"

#include <float.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#if defined(_WIN32)
#include <windows.h>
static double pf_now_ms(void) {
    LARGE_INTEGER frequency, counter;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&counter);
    return (double)counter.QuadPart * 1000.0 / (double)frequency.QuadPart;
}
#else
#include <time.h>
static double pf_now_ms(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1000000.0;
}
#endif

#define EARTH_RADIUS_M 6371000.0
#define DEG_TO_RAD 0.017453292519943295769236907684886
#define PF_CLOSED_WEIGHT 1e8

typedef struct {
    int32_t node;
    double key; /* Dijkstra için g(u), A* için f(u) = g(u) + h(u) */
} HeapItem;

typedef struct {
    HeapItem *items;
    int32_t *pos; /* pos[node] = heap indeksi, yoksa -1 */
    int32_t size;
} MinHeap;

static inline void heap_swap(MinHeap *h, int32_t a, int32_t b) {
    HeapItem tmp = h->items[a];
    h->items[a] = h->items[b];
    h->items[b] = tmp;
    h->pos[h->items[a].node] = a;
    h->pos[h->items[b].node] = b;
}

static void heap_sift_up(MinHeap *h, int32_t idx) {
    while (idx > 0) {
        int32_t parent = (idx - 1) / 2;
        if (h->items[idx].key >= h->items[parent].key) break;
        heap_swap(h, idx, parent);
        idx = parent;
    }
}

static void heap_sift_down(MinHeap *h, int32_t idx) {
    for (;;) {
        int32_t smallest = idx;
        int32_t left = idx * 2 + 1;
        int32_t right = left + 1;
        if (left < h->size && h->items[left].key < h->items[smallest].key)
            smallest = left;
        if (right < h->size && h->items[right].key < h->items[smallest].key)
            smallest = right;
        if (smallest == idx) break;
        heap_swap(h, idx, smallest);
        idx = smallest;
    }
}

/* Düğümü ekler veya zaten yığındaysa anahtarını düşürür. Zaman O(log V). */
static void heap_push_or_decrease(MinHeap *h, int32_t node, double key) {
    int32_t idx = h->pos[node];
    if (idx < 0) {
        idx = h->size++;
        h->items[idx].node = node;
        h->items[idx].key = key;
        h->pos[node] = idx;
        heap_sift_up(h, idx);
    } else if (key < h->items[idx].key) {
        h->items[idx].key = key;
        heap_sift_up(h, idx);
    }
}

/* En küçük anahtarlı düğümü çıkarır. Zaman O(log V). */
static HeapItem heap_pop(MinHeap *h) {
    HeapItem root = h->items[0];
    h->pos[root.node] = -1;
    h->size--;
    if (h->size > 0) {
        h->items[0] = h->items[h->size];
        h->pos[h->items[0].node] = 0;
        heap_sift_down(h, 0);
    }
    return root;
}

/* İki koordinat arasındaki Haversine mesafesi (metre). */
static inline double haversine_meters(double lat1, double lon1, double lat2, double lon2) {
    double phi1 = lat1 * DEG_TO_RAD;
    double phi2 = lat2 * DEG_TO_RAD;
    double d_phi = (lat2 - lat1) * DEG_TO_RAD;
    double d_lon = (lon2 - lon1) * DEG_TO_RAD;
    double s1 = sin(d_phi * 0.5);
    double s2 = sin(d_lon * 0.5);
    double a = s1 * s1 + cos(phi1) * cos(phi2) * s2 * s2;
    if (a > 1.0) a = 1.0;
    if (a < 0.0) a = 0.0;
    return 2.0 * EARTH_RADIUS_M * asin(sqrt(a));
}

/* Ortak CSR arama çekirdeği (use_astar == 0 -> Dijkstra, 1 -> A*).
 * Zaman O((V + E) log V), çalışma belleği O(V).
 */
static double search_csr(const int32_t *row_ptr, const int32_t *col_idx,
                         const double *w, const double *lat, const double *lon,
                         double heuristic_scale, int32_t use_astar,
                         int32_t n, int32_t src, int32_t dst,
                         int32_t *path_out, int32_t *path_len,
                         int32_t *visited_out, int32_t *visited_count,
                         uint64_t *mem_bytes_out) {
    if (path_len != NULL) *path_len = 0;
    if (visited_count != NULL) *visited_count = 0;
    if (mem_bytes_out != NULL) *mem_bytes_out = 0;

    if (n <= 0 || row_ptr == NULL || src < 0 || src >= n || dst < 0 || dst >= n)
        return -1.0;
    int32_t m = row_ptr[n];
    if (row_ptr[0] != 0 || m < 0) return -1.0;
    if (m > 0 && (col_idx == NULL || w == NULL)) return -1.0;
    if (use_astar && (lat == NULL || lon == NULL || heuristic_scale < 0.0))
        return -1.0;

    if (src == dst) {
        if (path_out != NULL) path_out[0] = src;
        if (path_len != NULL) *path_len = 1;
        if (visited_out != NULL) visited_out[0] = src;
        if (visited_count != NULL) *visited_count = 1;
        return 0.0;
    }

    size_t vn = (size_t)n;
    double *dist = (double *)malloc(vn * sizeof(double));
    int32_t *parent = (int32_t *)malloc(vn * sizeof(int32_t));
    uint8_t *closed = (uint8_t *)calloc(vn, sizeof(uint8_t));
    HeapItem *heap_items = (HeapItem *)malloc(vn * sizeof(HeapItem));
    int32_t *heap_pos = (int32_t *)malloc(vn * sizeof(int32_t));

    if (dist == NULL || parent == NULL || closed == NULL ||
        heap_items == NULL || heap_pos == NULL) {
        free(dist);
        free(parent);
        free(closed);
        free(heap_items);
        free(heap_pos);
        return -1.0;
    }

    if (mem_bytes_out != NULL) {
        *mem_bytes_out = (uint64_t)vn * (
            (uint64_t)sizeof(double) +
            (uint64_t)sizeof(int32_t) +
            (uint64_t)sizeof(uint8_t) +
            (uint64_t)sizeof(HeapItem) +
            (uint64_t)sizeof(int32_t)
        );
    }

    for (int32_t i = 0; i < n; ++i) {
        dist[i] = DBL_MAX;
        parent[i] = -1;
        heap_pos[i] = -1;
    }

    MinHeap heap = {heap_items, heap_pos, 0};
    double dst_lat = use_astar ? lat[dst] : 0.0;
    double dst_lon = use_astar ? lon[dst] : 0.0;

    dist[src] = 0.0;
    double start_key = use_astar
        ? haversine_meters(lat[src], lon[src], dst_lat, dst_lon) * heuristic_scale
        : 0.0;
    heap_push_or_decrease(&heap, src, start_key);

    int32_t visited = 0;
    int32_t found = 0;

    while (heap.size > 0) {
        HeapItem cur = heap_pop(&heap);
        int32_t u = cur.node;
        if (!closed[u]) {
            closed[u] = 1;
            if (visited_out != NULL && visited < n) visited_out[visited] = u;
            visited++;
        }
        if (u == dst) {
            found = 1;
            break;
        }
        int32_t edge_start = row_ptr[u];
        int32_t edge_end = row_ptr[u + 1];
        if (edge_start < 0 || edge_end < edge_start || edge_end > m) {
            found = -1;
            break;
        }
        for (int32_t e = edge_start; e < edge_end; ++e) {
            int32_t v = col_idx[e];
            double weight = w[e];
            if (v < 0 || v >= n || weight < 0.0) {
                found = -1;
                break;
            }
            if (weight >= PF_CLOSED_WEIGHT) {
                continue; /* kapalı yol kenarı */
            }
            double cand_g = dist[u] + weight;
            if (cand_g < dist[v]) {
                dist[v] = cand_g;
                parent[v] = u;
                double key = cand_g;
                if (use_astar) {
                    key += haversine_meters(lat[v], lon[v], dst_lat, dst_lon) * heuristic_scale;
                }
                heap_push_or_decrease(&heap, v, key);
            }
        }
        if (found < 0) break;
    }

    if (visited_count != NULL) *visited_count = visited;

    double result = -1.0;
    if (found == 1 && dist[dst] < DBL_MAX) {
        result = dist[dst];
        int32_t len = 0;
        for (int32_t cur = dst; cur != -1 && len < n; cur = parent[cur]) len++;
        if (path_len != NULL) *path_len = len;
        if (path_out != NULL) {
            int32_t idx = len - 1;
            for (int32_t cur = dst; cur != -1 && idx >= 0; cur = parent[cur]) {
                path_out[idx--] = cur;
            }
        }
    }

    free(dist);
    free(parent);
    free(closed);
    free(heap_items);
    free(heap_pos);
    return result;
}

EXPORT double dijkstra_csr(const int32_t *row_ptr, const int32_t *col_idx,
                           const double *w, int32_t n, int32_t src, int32_t dst,
                           int32_t *path_out, int32_t *path_len,
                           int32_t *visited_out, int32_t *visited_count) {
    return search_csr(row_ptr, col_idx, w, NULL, NULL, 0.0, 0,
                      n, src, dst, path_out, path_len, visited_out, visited_count, NULL);
}

EXPORT double astar_csr(const int32_t *row_ptr, const int32_t *col_idx,
                        const double *w, const double *lat, const double *lon,
                        double heuristic_scale, int32_t n, int32_t src, int32_t dst,
                        int32_t *path_out, int32_t *path_len,
                        int32_t *visited_out, int32_t *visited_count) {
    return search_csr(row_ptr, col_idx, w, lat, lon, heuristic_scale, 1,
                      n, src, dst, path_out, path_len, visited_out, visited_count, NULL);
}

EXPORT double bench_pathfinding(int32_t algo, const int32_t *row_ptr,
                                const int32_t *col_idx, const double *w,
                                const double *lat, const double *lon,
                                double heuristic_scale, int32_t n,
                                int32_t src, int32_t dst, int32_t repeats,
                                uint64_t *peak_mem_bytes,
                                int32_t *visited_count_out) {
    if ((algo != 0 && algo != 1) || repeats <= 0 || n <= 0) return -1.0;
    int32_t *path_buf = (int32_t *)malloc((size_t)n * sizeof(int32_t));
    if (path_buf == NULL) return -1.0;

    double total_ms = 0.0;
    uint64_t peak = 0;
    int32_t last_visited = 0;

    for (int32_t r = 0; r < repeats; ++r) {
        int32_t plen = 0;
        int32_t vcnt = 0;
        uint64_t mem = 0;
        double start = pf_now_ms();
        double cost = search_csr(row_ptr, col_idx, w, lat, lon, heuristic_scale, algo,
                                 n, src, dst, path_buf, &plen, NULL, &vcnt, &mem);
        total_ms += pf_now_ms() - start;
        if (mem > peak) peak = mem;
        last_visited = vcnt;
        if (cost < 0.0 && vcnt == 0 && src != dst) {
            free(path_buf);
            return -1.0;
        }
    }

    free(path_buf);
    if (peak_mem_bytes != NULL) *peak_mem_bytes = peak;
    if (visited_count_out != NULL) *visited_count_out = last_visited;
    return total_ms / (double)repeats;
}

EXPORT int32_t dijkstra_all_csr(const int32_t *row_ptr, const int32_t *col_idx,
                                const double *w, int32_t n, int32_t src,
                                double *dist_out, int32_t *visited_count_out) {
    if (visited_count_out != NULL) *visited_count_out = 0;
    if (n <= 0 || row_ptr == NULL || dist_out == NULL || src < 0 || src >= n)
        return -1;
    int32_t m = row_ptr[n];
    if (row_ptr[0] != 0 || m < 0) return -1;
    if (m > 0 && (col_idx == NULL || w == NULL)) return -1;

    size_t vn = (size_t)n;
    uint8_t *closed = (uint8_t *)calloc(vn, sizeof(uint8_t));
    HeapItem *heap_items = (HeapItem *)malloc(vn * sizeof(HeapItem));
    int32_t *heap_pos = (int32_t *)malloc(vn * sizeof(int32_t));
    if (closed == NULL || heap_items == NULL || heap_pos == NULL) {
        free(closed);
        free(heap_items);
        free(heap_pos);
        return -1;
    }

    for (int32_t i = 0; i < n; ++i) {
        dist_out[i] = DBL_MAX;
        heap_pos[i] = -1;
    }

    MinHeap heap = {heap_items, heap_pos, 0};
    dist_out[src] = 0.0;
    heap_push_or_decrease(&heap, src, 0.0);

    int32_t visited = 0;
    int32_t status = 0;

    while (heap.size > 0) {
        HeapItem cur = heap_pop(&heap);
        int32_t u = cur.node;
        if (!closed[u]) {
            closed[u] = 1;
            visited++;
        }
        int32_t edge_start = row_ptr[u];
        int32_t edge_end = row_ptr[u + 1];
        if (edge_start < 0 || edge_end < edge_start || edge_end > m) {
            status = -1;
            break;
        }
        for (int32_t e = edge_start; e < edge_end; ++e) {
            int32_t v = col_idx[e];
            double weight = w[e];
            if (v < 0 || v >= n || weight < 0.0) {
                status = -1;
                break;
            }
            if (weight >= PF_CLOSED_WEIGHT) {
                continue;
            }
            double cand_g = dist_out[u] + weight;
            if (cand_g < dist_out[v]) {
                dist_out[v] = cand_g;
                heap_push_or_decrease(&heap, v, cand_g);
            }
        }
        if (status < 0) break;
    }

    for (int32_t i = 0; i < n; ++i) {
        if (dist_out[i] >= DBL_MAX * 0.5) {
            dist_out[i] = -1.0;
        }
    }

    if (visited_count_out != NULL) *visited_count_out = visited;
    free(closed);
    free(heap_items);
    free(heap_pos);
    return status;
}
