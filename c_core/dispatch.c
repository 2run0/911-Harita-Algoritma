/* Üye 2 — Kaynak atama: Greedy vs. 0/1 Knapsack DP.
 * Harici kütüphane kullanılmaz; yalnızca C11 standart kitaplığı.
 */
#include "engine.h"

#include <float.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#include <windows.h>
static double dispatch_now_ms(void) {
    LARGE_INTEGER frequency, counter;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&counter);
    return (double)counter.QuadPart * 1000.0 / (double)frequency.QuadPart;
}
#else
#include <time.h>
static double dispatch_now_ms(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1000000.0;
}
#endif

/* Ortak girdi doğrulaması. Zaman O(n), ek bellek O(1).
 * Geçerliyse 1, değilse 0 döner.
 */
static int validate_input(const Call *calls, const int32_t *costs, int32_t n,
                          int32_t capacity, const int32_t *selected_out) {
    if (n < 0 || capacity < 0) return 0;
    if (n > 0 && (calls == NULL || costs == NULL || selected_out == NULL)) return 0;
    for (int32_t i = 0; i < n; ++i)
        if (costs[i] < 0) return 0;
    return 1;
}

/* Çıktı dizisini sıfırlar. Zaman O(n), ek bellek O(1). */
static void clear_selection(int32_t *selected_out, int32_t n) {
    if (selected_out == NULL || n <= 0) return;
    memset(selected_out, 0, (size_t)n * sizeof(int32_t));
}

/* a, b indeksli ihbarlardan a'nın Greedy sırasında önce gelip gelmeyeceği.
 * Ölçüt: oran azalan; eşitlikte puan azalan; sonra maliyet artan.
 * Tam eşitlikte 0 döner (merge sort kararlılığı giriş sırasını korur).
 */
static int ratio_before(int32_t a, int32_t b, const double *ratio,
                        const Call *calls, const int32_t *costs) {
    if (ratio[a] != ratio[b]) return ratio[a] > ratio[b];
    if (calls[a].puan != calls[b].puan) return calls[a].puan > calls[b].puan;
    return costs[a] < costs[b];
}

/* İndeks dizisini Greedy ölçütüne göre kararlı, alttan üste (bottom-up)
 * merge sort ile sıralar. Özyineleme yok, dolayısıyla yığın taşması riski yok.
 * Zaman O(n log n), ek bellek O(n) (buffer çağırandan gelir).
 */
static void sort_indices_by_ratio(int32_t *idx, int32_t *buffer, int32_t n,
                                  const double *ratio, const Call *calls,
                                  const int32_t *costs) {
    int32_t *src = idx;
    int32_t *dst = buffer;
    for (int64_t width = 1; width < n; width *= 2) {
        for (int64_t left = 0; left < n; left += 2 * width) {
            int64_t mid = left + width < n ? left + width : n;
            int64_t right = left + 2 * width < n ? left + 2 * width : n;
            int64_t i = left, j = mid, k = left;
            while (i < mid && j < right) {
                /* Sağdaki kesin önceyse onu al; aksi halde soldaki (kararlılık). */
                if (ratio_before(src[j], src[i], ratio, calls, costs)) dst[k++] = src[j++];
                else dst[k++] = src[i++];
            }
            while (i < mid) dst[k++] = src[i++];
            while (j < right) dst[k++] = src[j++];
        }
        int32_t *tmp = src;
        src = dst;
        dst = tmp;
    }
    if (src != idx) memcpy(idx, src, (size_t)n * sizeof(int32_t));
}

/* Greedy atama: puan/maliyet oranı en yüksekten başlayarak bütçeye sığanı seçer.
 * Sığmayan ihbar atlanır, tarama sürer. Maliyeti 0 olan ihbarın oranı sonsuz kabul edilir.
 * Zaman O(n log n), ek bellek O(n).
 */
EXPORT double greedy_assign(const Call *calls, const int32_t *costs, int32_t n,
                            int32_t capacity, int32_t *selected_out) {
    if (!validate_input(calls, costs, n, capacity, selected_out)) {
        if (n > 0) clear_selection(selected_out, n);
        return -1.0;
    }
    if (n == 0) return 0.0;
    clear_selection(selected_out, n);

    int32_t *idx = (int32_t *)malloc((size_t)n * sizeof(int32_t));
    int32_t *buffer = (int32_t *)malloc((size_t)n * sizeof(int32_t));
    double *ratio = (double *)malloc((size_t)n * sizeof(double));
    if (idx == NULL || buffer == NULL || ratio == NULL) {
        free(idx);
        free(buffer);
        free(ratio);
        return -1.0;
    }

    int32_t m = 0; /* yalnızca aday (puan > 0, maliyet <= kapasite) ihbarlar sıralanır */
    for (int32_t i = 0; i < n; ++i) {
        ratio[i] = costs[i] == 0 ? DBL_MAX : calls[i].puan / (double)costs[i];
        if (calls[i].puan > 0.0 && costs[i] <= capacity) idx[m++] = i;
    }
    sort_indices_by_ratio(idx, buffer, m, ratio, calls, costs);

    int64_t remaining = capacity;
    double total = 0.0;
    for (int32_t k = 0; k < m; ++k) {
        int32_t i = idx[k];
        if ((int64_t)costs[i] <= remaining) {
            selected_out[i] = 1;
            remaining -= costs[i];
            total += calls[i].puan;
        }
    }

    free(idx);
    free(buffer);
    free(ratio);
    return total;
}

/* 0/1 Knapsack bottom-up DP.
 * dp[w]: w bütçesiyle ulaşılabilecek en yüksek toplam puan (1D, ters yönde güncellenir).
 * keep[i*(W+1)+w] = 1: i. ihbar, w bütçesindeki optimumda seçildi (geri izleme için).
 * Zaman O(n*W), ek bellek O(W) double + O(n*W) bayt; hepsi heap üzerinde ve sonunda free edilir.
 */
EXPORT double knapsack_assign(const Call *calls, const int32_t *costs, int32_t n,
                              int32_t capacity, int32_t *selected_out) {
    if (!validate_input(calls, costs, n, capacity, selected_out)) {
        if (n > 0) clear_selection(selected_out, n);
        return -1.0;
    }
    if (n == 0) return 0.0;
    clear_selection(selected_out, n);

    size_t width = (size_t)capacity + 1u;
    if (width > SIZE_MAX / sizeof(double) || width > SIZE_MAX / (size_t)n) return -1.0;

    double *dp = (double *)calloc(width, sizeof(double));
    uint8_t *keep = (uint8_t *)calloc((size_t)n * width, sizeof(uint8_t));
    if (dp == NULL || keep == NULL) {
        free(dp);
        free(keep);
        return -1.0;
    }

    for (int32_t i = 0; i < n; ++i) {
        double value = calls[i].puan;
        int32_t cost = costs[i];
        if (value <= 0.0 || cost > capacity) continue; /* asla seçilmez */
        uint8_t *row = keep + (size_t)i * width;
        /* Ters yön: her ihbar en fazla bir kez kullanılır (0/1). */
        for (int32_t w = capacity; w >= cost; --w) {
            double candidate = dp[w - cost] + value;
            if (candidate > dp[w]) {
                dp[w] = candidate;
                row[w] = 1;
            }
        }
    }

    /* Geri izleme: son ihbardan başa doğru seçilenleri çıkar. */
    double total = 0.0;
    int32_t w = capacity;
    for (int32_t i = n - 1; i >= 0; --i) {
        if (keep[(size_t)i * width + (size_t)w]) {
            selected_out[i] = 1;
            total += calls[i].puan;
            w -= costs[i];
        }
    }

    free(dp);
    free(keep);
    return total;
}

/* Seçilen algoritmanın ortalama çalışma süresini ölçer (ms).
 * Çıktı tamponu ölçüm dışında bir kez ayrılır.
 * Zaman O(repeats * algoritma), ek bellek O(n) + algoritmanın kendi belleği.
 */
EXPORT double bench_dispatch(int32_t algo, const Call *calls, const int32_t *costs,
                             int32_t n, int32_t capacity, int32_t repeats) {
    if ((algo != 0 && algo != 1) || repeats <= 0 || n < 0 || capacity < 0) return -1.0;
    if (n == 0) return 0.0;
    int32_t *selected = (int32_t *)malloc((size_t)n * sizeof(int32_t));
    if (selected == NULL) return -1.0;

    double total_ms = 0.0;
    for (int32_t r = 0; r < repeats; ++r) {
        double start = dispatch_now_ms();
        double result = algo == 0
            ? greedy_assign(calls, costs, n, capacity, selected)
            : knapsack_assign(calls, costs, n, capacity, selected);
        total_ms += dispatch_now_ms() - start;
        if (result < 0.0) {
            free(selected);
            return -1.0;
        }
    }
    free(selected);
    return total_ms / (double)repeats;
}
