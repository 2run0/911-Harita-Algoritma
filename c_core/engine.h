#ifndef ENGINE_H
#define ENGINE_H

#include <stdint.h>

#if defined(_WIN32)
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    int32_t id;          /* ihbar kimliği */
    int32_t node_id;     /* olay yerinin kavşak kimliği */
    int32_t tur;         /* 0=SAĞLIK, 1=YANGIN, 2=ASAYİŞ */
    int32_t oncelik;     /* 1 (en düşük) .. 5 (en yüksek) */
    int32_t gelis_tick;  /* ihbarın geldiği sanal dakika */
    double puan;         /* sıralama anahtarı: öncelik ve bekleme ağırlığı */
} Call;

/* Üye 3 — sorting.c
 * merge_sort_calls: Kararlı, O(n log n) zaman, O(n) ek bellek.
 * heap_sort_calls: Kararsız, O(n log n) zaman, O(1) ek bellek.
 */
EXPORT void merge_sort_calls(Call *arr, int32_t n);
EXPORT void heap_sort_calls(Call *arr, int32_t n);
EXPORT int32_t is_sorted_calls(const Call *arr, int32_t n);
EXPORT void compute_scores(Call *arr, int32_t n, int32_t now_tick,
                           double w_oncelik, double w_bekleme);
EXPORT double bench_sort(int32_t algo, Call *arr, int32_t n, int32_t repeats);

/* Üye 1 — pathfinding.c (yalnızca imza taslağı)
 * EXPORT double dijkstra_csr(const int32_t *row_ptr, const int32_t *col_idx,
 *     const double *w, int32_t n, int32_t src, int32_t dst,
 *     int32_t *path_out, int32_t *path_len, int32_t *visited_out);
 * EXPORT double astar_csr(...);
 */

/* Üye 2 — dispatch.c (yalnızca imza taslağı)
 * EXPORT double greedy_assign(...);
 * EXPORT double knapsack_assign(...);
 */

#ifdef __cplusplus
}
#endif

#endif /* ENGINE_H */
