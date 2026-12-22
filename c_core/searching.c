/* Çağrı Kaydı Sorgulama: Linear Search O(n) vs. Binary Search O(log n).
 * Harici kütüphane kullanılmaz; yalnızca C11 standart kitaplığı.
 */
#include "engine.h"

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#include <windows.h>
static double search_now_ms(void) {
    LARGE_INTEGER frequency, counter;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&counter);
    return (double)counter.QuadPart * 1000.0 / (double)frequency.QuadPart;
}
#else
#include <time.h>
static double search_now_ms(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1000000.0;
}
#endif

static inline void swap_call_item(Call *a, Call *b) {
    Call tmp = *a;
    *a = *b;
    *b = tmp;
}

/* ID'ye göre max-heap sift_down: yerinde artan sıralama için.
 * Zaman O(log n), ek bellek O(1).
 */
static void sift_down_by_id(Call *arr, int32_t root, int32_t heap_size) {
    for (;;) {
        int32_t largest = root;
        int64_t left = (int64_t)root * 2 + 1;
        int64_t right = left + 1;
        if (left < heap_size && arr[(int32_t)left].id > arr[largest].id)
            largest = (int32_t)left;
        if (right < heap_size && arr[(int32_t)right].id > arr[largest].id)
            largest = (int32_t)right;
        if (largest == root) return;
        swap_call_item(&arr[root], &arr[largest]);
        root = largest;
    }
}

/* Çağrıları ID alanına göre artan sırada yerinde (in-place) sıralar.
 * Zaman O(n log n), ek bellek O(1).
 */
EXPORT void sort_calls_by_id(Call *arr, int32_t n) {
    if (arr == NULL || n <= 1) return;
    for (int64_t i = (int64_t)n / 2 - 1; i >= 0; --i) {
        sift_down_by_id(arr, (int32_t)i, n);
    }
    for (int32_t end = n - 1; end > 0; --end) {
        swap_call_item(&arr[0], &arr[end]);
        sift_down_by_id(arr, 0, end);
    }
}

/* Dizinin ID'ye göre artan sırada olup olmadığını doğrular.
 * Zaman O(n), ek bellek O(1).
 */
EXPORT int32_t is_sorted_calls_by_id(const Call *arr, int32_t n) {
    if (n < 0 || (n > 0 && arr == NULL)) return 0;
    for (int32_t i = 1; i < n; ++i) {
        if (arr[i - 1].id > arr[i].id) return 0;
    }
    return 1;
}

/* Doğrusal Arama (Linear Search): Sırasız çağrı dizisinde ID sorgular.
 * Zaman O(n), ek bellek O(1). Bulunan indeksi, yoksa -1 döndürür.
 */
EXPORT int32_t linear_search_call_by_id(const Call *arr, int32_t n,
                                        int32_t target_id, int32_t *steps_out) {
    if (steps_out != NULL) *steps_out = 0;
    if (arr == NULL || n <= 0) return -1;

    int32_t steps = 0;
    for (int32_t i = 0; i < n; ++i) {
        steps++;
        if (arr[i].id == target_id) {
            if (steps_out != NULL) *steps_out = steps;
            return i;
        }
    }
    if (steps_out != NULL) *steps_out = steps;
    return -1;
}

/* İkili Arama (Binary Search): ID'ye göre artan sıralı dizide ID sorgular.
 * Zaman O(log n), ek bellek O(1). Bulunan indeksi, yoksa -1 döndürür.
 */
EXPORT int32_t binary_search_call_by_id(const Call *sorted_arr, int32_t n,
                                        int32_t target_id, int32_t *steps_out) {
    if (steps_out != NULL) *steps_out = 0;
    if (sorted_arr == NULL || n <= 0) return -1;

    int32_t lo = 0;
    int32_t hi = n - 1;
    int32_t steps = 0;

    while (lo <= hi) {
        steps++;
        int32_t mid = lo + (hi - lo) / 2;
        int32_t mid_id = sorted_arr[mid].id;
        if (mid_id == target_id) {
            if (steps_out != NULL) *steps_out = steps;
            return mid;
        }
        if (mid_id < target_id) {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }

    if (steps_out != NULL) *steps_out = steps;
    return -1;
}

/* C çekirdeği toplu arama benchmark'ı.
 * algo 0: Linear Search (q_count sorgu) -> O(q_count * n)
 * algo 1: Binary Search (önceden ID-sıralı dizi üzerinde q_count sorgu) -> O(q_count * log n)
 * algo 2: Sort-by-ID + Binary Search (indeks kurulumu dahil amortize) -> O(n log n + q_count * log n)
 * Dönüş: repeats tekrarın ortalama süresi (ms); hatada -1.0.
 */
EXPORT double bench_search(int32_t algo, const Call *arr, int32_t n,
                           const int32_t *query_ids, int32_t q_count,
                           int32_t repeats, uint64_t *total_steps_out) {
    if (total_steps_out != NULL) *total_steps_out = 0;
    if ((algo < 0 || algo > 2) || repeats <= 0 || n < 0 || q_count < 0) return -1.0;
    if (n > 0 && arr == NULL) return -1.0;
    if (q_count > 0 && query_ids == NULL) return -1.0;
    if (n == 0 || q_count == 0) return 0.0;
    if ((size_t)n > SIZE_MAX / sizeof(Call)) return -1.0;

    Call *work = NULL;
    if (algo == 2) {
        work = (Call *)malloc((size_t)n * sizeof(Call));
        if (work == NULL) return -1.0;
    }

    volatile int32_t sink = 0;
    uint64_t batch_steps = 0;
    double total_ms = 0.0;

    for (int32_t r = 0; r < repeats; ++r) {
        uint64_t steps_acc = 0;
        if (algo == 2) {
            memcpy(work, arr, (size_t)n * sizeof(Call));
        }
        double start = search_now_ms();
        if (algo == 0) {
            for (int32_t q = 0; q < q_count; ++q) {
                int32_t st = 0;
                sink ^= linear_search_call_by_id(arr, n, query_ids[q], &st);
                steps_acc += (uint64_t)st;
            }
        } else if (algo == 1) {
            for (int32_t q = 0; q < q_count; ++q) {
                int32_t st = 0;
                sink ^= binary_search_call_by_id(arr, n, query_ids[q], &st);
                steps_acc += (uint64_t)st;
            }
        } else {
            sort_calls_by_id(work, n);
            for (int32_t q = 0; q < q_count; ++q) {
                int32_t st = 0;
                sink ^= binary_search_call_by_id(work, n, query_ids[q], &st);
                steps_acc += (uint64_t)st;
            }
        }
        total_ms += search_now_ms() - start;
        batch_steps = steps_acc;
    }

    (void)sink;
    free(work);
    if (total_steps_out != NULL) *total_steps_out = batch_steps;
    return total_ms / (double)repeats;
}
