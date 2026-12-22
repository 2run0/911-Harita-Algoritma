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

/* Üye 1 — pathfinding.c
 * CSR (Compressed Sparse Row) graf üzerinde sıfırdan Binary Min-Heap ile
 * Dijkstra ve Haversine sezgiselini kullanan A* en kısa yol araması.
 *   row_ptr          : n + 1 elemanlık ofset dizisi (row_ptr[0] == 0).
 *   col_idx, w       : row_ptr[n] elemanlık hedef düğüm ve ağırlık (>= 0) dizileri.
 *   lat, lon         : n elemanlık derece cinsinden enlem/boylam dizileri (A* için).
 *   heuristic_scale  : Haversine (metre) -> ağırlık birimi katsayısı (>= 0;
 *                      ağırlık metre ise 1.0, dakika ise 60/(max_hiz_kmh*1000)).
 *   path_out         : opsiyonel (NULL olabilir), n elemanlık yol çıktısı [src..dst].
 *   path_len         : opsiyonel (NULL olabilir), yol düğüm sayısı (ulaşılamazsa 0).
 *   visited_out      : opsiyonel (NULL olabilir), n elemanlık taranan düğüm listesi.
 *   visited_count    : opsiyonel (NULL olabilir), taranan düğüm sayısı.
 * Dönüş: en kısa yol maliyeti (>= 0.0); yol yoksa veya geçersiz girdide -1.0.
 *
 * bench_pathfinding: algo 0=Dijkstra, 1=A*; repeats tekrarın ortalama süresi (ms).
 *   peak_mem_bytes   : opsiyonel, algoritmanın kullandığı tepe çalışma belleği (byte).
 *   visited_count_out: opsiyonel, tek çalıştırmada taranan düğüm sayısı.
 */
EXPORT double dijkstra_csr(const int32_t *row_ptr, const int32_t *col_idx,
                           const double *w, int32_t n, int32_t src, int32_t dst,
                           int32_t *path_out, int32_t *path_len,
                           int32_t *visited_out, int32_t *visited_count);
EXPORT double astar_csr(const int32_t *row_ptr, const int32_t *col_idx,
                        const double *w, const double *lat, const double *lon,
                        double heuristic_scale, int32_t n, int32_t src, int32_t dst,
                        int32_t *path_out, int32_t *path_len,
                        int32_t *visited_out, int32_t *visited_count);
EXPORT double bench_pathfinding(int32_t algo, const int32_t *row_ptr,
                                const int32_t *col_idx, const double *w,
                                const double *lat, const double *lon,
                                double heuristic_scale, int32_t n,
                                int32_t src, int32_t dst, int32_t repeats,
                                uint64_t *peak_mem_bytes,
                                int32_t *visited_count_out);

/* Üye 2 — dispatch.c
 * Ortak sözleşme (0/1 Knapsack modeli):
 *   calls[i].puan  : ihbarın değeri (kazanç); puan <= 0 olan ihbar hiçbir zaman atanmaz.
 *   costs[i]       : ihbarın tam sayı maliyeti/süresi (sanal dakika); costs[i] >= 0.
 *   capacity       : toplam kapasite/zaman bütçesi; capacity >= 0.
 *   selected_out[i]: 1 = atandı, 0 = ertelendi (n elemanlık, çağıran ayırır).
 * Dönüş: seçilen ihbarların toplam puanı (>= 0); geçersiz girdi veya bellek
 * ayrılamazsa -1.0 döner ve (selected_out geçerliyse) tüm çıktı 0 yapılır.
 *
 * greedy_assign  : puan/maliyet oranına göre azalan sıralayıp sığanı seçer.
 *                  Zaman O(n log n), ek bellek O(n); optimal olmayabilir.
 * knapsack_assign: bottom-up 0/1 Knapsack DP; kesin optimum.
 *                  Zaman O(n*W), ek bellek O(W) dp + O(n*W) bayt geri izleme tablosu.
 * bench_dispatch : algo 0=Greedy, 1=DP; repeats tekrarın ortalama süresi (ms).
 *                  Geçersiz parametrede -1.0 döner.
 */
EXPORT double greedy_assign(const Call *calls, const int32_t *costs, int32_t n,
                            int32_t capacity, int32_t *selected_out);
EXPORT double knapsack_assign(const Call *calls, const int32_t *costs, int32_t n,
                              int32_t capacity, int32_t *selected_out);
EXPORT double bench_dispatch(int32_t algo, const Call *calls, const int32_t *costs,
                             int32_t n, int32_t capacity, int32_t repeats);

#ifdef __cplusplus
}
#endif

#endif /* ENGINE_H */
