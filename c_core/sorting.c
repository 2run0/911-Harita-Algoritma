#include "engine.h"

#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#include <windows.h>
static double now_ms(void) {
    LARGE_INTEGER frequency, counter;
    QueryPerformanceFrequency(&frequency);
    QueryPerformanceCounter(&counter);
    return (double)counter.QuadPart * 1000.0 / (double)frequency.QuadPart;
}
#else
#include <time.h>
static double now_ms(void) {
    struct timespec ts;
    timespec_get(&ts, TIME_UTC);
    return (double)ts.tv_sec * 1000.0 + (double)ts.tv_nsec / 1000000.0;
}
#endif

#define INSERTION_THRESHOLD 16

/* Puanı azalan sırada karşılaştırır. Zaman O(1), ek bellek O(1); kararlılık sağlamaz. */
static inline int cmp_call(const Call *a, const Call *b) {
    if (a->puan > b->puan) return 1;
    if (a->puan < b->puan) return -1;
    return 0;
}

/* İki kaydı yer değiştirir. Zaman O(1), ek bellek O(1); kararlılık sağlamaz. */
static inline void swap_call(Call *a, Call *b) {
    Call temp = *a;
    *a = *b;
    *b = temp;
}

/* Küçük aralığı kararlı insertion sort ile sıralar.
 * Zaman O(k^2), ek bellek O(1), kararlı; yalnızca k<=16 taban aralığı için.
 * Ön koşul: arr geçerli bir aralığı göstermelidir.
 */
static void insertion_sort(Call *arr, int32_t left, int32_t right) {
    for (int32_t i = left + 1; i <= right; ++i) {
        Call value = arr[i];
        int32_t j = i;
        while (j > left && arr[j - 1].puan < value.puan) {
            arr[j] = arr[j - 1];
            --j;
        }
        arr[j] = value;
    }
}

/* Bir aralığı tampon kullanarak kararlı biçimde birleştirir.
 * Zaman O(n), ek bellek O(n); eşit puanda sol elemanı seçtiği için kararlı.
 * Ön koşul: iki alt aralık azalan sırada ve buffer yeterli boyutta olmalıdır.
 */
static void merge_range(Call *arr, Call *buffer, int32_t left,
                        int32_t middle, int32_t right) {
    int32_t i = left, j = middle + 1, k = left;
    while (i <= middle && j <= right) {
        if (arr[i].puan >= arr[j].puan) buffer[k++] = arr[i++];
        else buffer[k++] = arr[j++];
    }
    while (i <= middle) buffer[k++] = arr[i++];
    while (j <= right) buffer[k++] = arr[j++];
    for (i = left; i <= right; ++i) arr[i] = buffer[i];
}

/* Top-down merge sort aralığını sıralar.
 * Zaman O(n log n), ek bellek O(n); kararlı.
 * Ön koşul: arr ve buffer n elemanlık geçerli alanlardır.
 */
static void merge_range_sort(Call *arr, Call *buffer, int32_t left, int32_t right) {
    int32_t length = right - left + 1;
    if (length <= INSERTION_THRESHOLD) {
        /* Küçük aralıklarda düşük sabit maliyetli insertion sort kullanılır. */
        insertion_sort(arr, left, right);
        return;
    }
    int32_t middle = left + (right - left) / 2;
    merge_range_sort(arr, buffer, left, middle);
    merge_range_sort(arr, buffer, middle + 1, right);
    merge_range(arr, buffer, left, middle, right);
}

/* Çağrıları puana göre azalan sırada kararlı biçimde sıralar.
 * Zaman O(n log n), ek bellek O(n); eşit puanlarda giriş sırasını korur.
 * Ön koşul: n>0 ise arr en az n Call içermelidir. n<=0 güvenlidir.
 * Bellek ayrılamazsa girdi değiştirilmeden döner.
 */
EXPORT void merge_sort_calls(Call *arr, int32_t n) {
    if (arr == NULL || n <= 1) return;
    if ((size_t)n > SIZE_MAX / sizeof(Call)) return;
    Call *buffer = (Call *)malloc((size_t)n * sizeof(Call));
    if (buffer == NULL) return;
    merge_range_sort(arr, buffer, 0, n - 1);
    free(buffer);
}

/* Max-heap içinde kökü aşağı indirir.
 * Zaman O(log n), ek bellek O(1); kararlılık sağlamaz.
 * Ön koşul: root ve heap_size geçerli, çocuk alt ağaçları heap olmalıdır.
 */
static void sift_down(Call *arr, int32_t root, int32_t heap_size) {
    for (;;) {
        int32_t largest = root;
        int64_t left = (int64_t)root * 2 + 1;
        int64_t right = left + 1;
        if (left < heap_size && cmp_call(&arr[(int32_t)left], &arr[largest]) > 0)
            largest = (int32_t)left;
        if (right < heap_size && cmp_call(&arr[(int32_t)right], &arr[largest]) > 0)
            largest = (int32_t)right;
        if (largest == root) return;
        swap_call(&arr[root], &arr[largest]);
        root = largest;
    }
}

/* Dizi üzerinde puanı en yüksek kökte tutan max-heap kurar.
 * Zaman O(n), ek bellek O(1); kararlılık sağlamaz.
 * Ön koşul: arr en az n eleman içerir.
 */
static void build_heap(Call *arr, int32_t n) {
    for (int64_t i = (int64_t)n / 2 - 1; i >= 0; --i)
        sift_down(arr, (int32_t)i, n);
}

/* Çağrıları puana göre azalan sırada yerinde sıralar.
 * Zaman O(n log n), ek bellek O(1); kararlı değildir.
 * Ön koşul: n>0 ise arr en az n Call içermelidir. n<=0 güvenlidir.
 */
EXPORT void heap_sort_calls(Call *arr, int32_t n) {
    if (arr == NULL || n <= 1) return;
    build_heap(arr, n);
    for (int32_t end = n - 1; end > 0; --end) {
        swap_call(&arr[0], &arr[end]);
        sift_down(arr, 0, end);
    }
    /* Max-heap çıkarımı artan sıra üretir; O(n) ters çevirme azalan sırayı verir. */
    for (int32_t left = 0, right = n - 1; left < right; ++left, --right)
        swap_call(&arr[left], &arr[right]);
}

/* Sıralı çağrıları doğrular.
 * Zaman O(n), ek bellek O(1); sıralamayı değiştirmez.
 * Ön koşul: n>0 ise arr geçerli olmalıdır; sıralıysa 1, değilse 0 döner.
 */
EXPORT int32_t is_sorted_calls(const Call *arr, int32_t n) {
    if (n < 0 || (n > 0 && arr == NULL)) return 0;
    for (int32_t i = 1; i < n; ++i)
        if (arr[i - 1].puan < arr[i].puan) return 0;
    return 1;
}

/* Her çağrının öncelik ve bekleme ağırlıklı puanını hesaplar.
 * Zaman O(n), ek bellek O(1); sıralama/kararlılık uygulamaz.
 * Ön koşul: n>0 ise arr geçerli, ağırlıklar sonlu değerler olmalıdır.
 */
EXPORT void compute_scores(Call *arr, int32_t n, int32_t now_tick,
                           double w_oncelik, double w_bekleme) {
    if (arr == NULL || n <= 0) return;
    for (int32_t i = 0; i < n; ++i) {
        int64_t wait = (int64_t)now_tick - (int64_t)arr[i].gelis_tick;
        if (wait < 0) wait = 0;
        arr[i].puan = (double)arr[i].oncelik * w_oncelik + (double)wait * w_bekleme;
    }
}

/* Algoritmanın sıralama süresini ortalama olarak ölçer; kopya maliyeti dışarıdadır.
 * Zaman O(repeats*n log n), ek bellek O(n); kararlılık seçilen algoritmaya bağlıdır.
 * Ön koşul: algo 0=merge, 1=heap; n>=0 ve repeats>0 olmalıdır.
 */
EXPORT double bench_sort(int32_t algo, Call *arr, int32_t n, int32_t repeats) {
    if (arr == NULL || n < 0 || repeats <= 0 || (algo != 0 && algo != 1)) return -1.0;
    if (n == 0) return 0.0;
    if ((size_t)n > SIZE_MAX / sizeof(Call)) return -1.0;
    Call *work = (Call *)malloc((size_t)n * sizeof(Call));
    if (work == NULL) return -1.0;
    double total = 0.0;
    for (int32_t repeat = 0; repeat < repeats; ++repeat) {
        memcpy(work, arr, (size_t)n * sizeof(Call));
        double start = now_ms();
        if (algo == 0) merge_sort_calls(work, n);
        else heap_sort_calls(work, n);
        total += now_ms() - start;
    }
    free(work);
    return total / (double)repeats;
}
