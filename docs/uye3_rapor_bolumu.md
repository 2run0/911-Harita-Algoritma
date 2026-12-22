# 112 Acil Çağrı Simülatörü — İhbar Önceliklendirme

## Problem ve sıralama ölçütü

112 simülasyonunda birden çok ihbar aynı anda bekler. Ekiplerin önce müdahale etmesi gereken kaydı seçebilmesi için ihbarlar tek bir puan üzerinden azalan sırada dizilir:

```text
puan = oncelik × w_oncelik + max(0, now_tick − gelis_tick) × w_bekleme
```

`oncelik` 1–5 aralığındadır. Bekleme bileşeni zaman ilerledikçe puanı artırarak düşük öncelikli çağrının süresiz beklemesi riskini azaltır. İki algoritma aynı puan ölçütünü kullanır; eşit puanlı çağrıların sırası algoritmalar arasındaki kararlılık farkını gösterir.

## Merge Sort sözde kodu

```text
MERGE-SORT(A, sol, sağ)
    eğer sağ − sol + 1 ≤ 16 ise
        INSERTION-SORT(A, sol, sağ)
        dön
    orta ← sol + ⌊(sağ − sol) / 2⌋
    MERGE-SORT(A, sol, orta)
    MERGE-SORT(A, orta + 1, sağ)
    iki azalan alt diziyi bir tamponda birleştir
    eşit puanda soldaki kaydı seç
    tamponu A aralığına kopyala
```

Küçük aralıkta insertion sort kullanmak, bölme ve birleştirme sabit maliyetini azaltır. Birleştirme sırasında eşit puanda sol kaydı önce almak kararlılığı korur. Tek `Call` tamponu bütün özyineleme boyunca yeniden kullanılır.

## Heap Sort sözde kodu

```text
HEAP-SORT(A)
    A üzerinde max-heap'i alttan üste kur
    son ← n − 1
    son > 0 iken
        kökü A[son] ile değiştir
        heap boyutunu bir azalt
        yeni kökü aşağı indir
        son'u bir azalt
    artan sıradaki A'yı yerinde ters çevir
```

Max-heap çıkarımı artan sırayı üretir; son bir yerinde ters çevirme azalan puan sırasını verir. Yığın aynı dizi içinde tutulur ve `sift_down` döngüseldir.

## Karmaşıklık

| Algoritma / işlem | En iyi | Ortalama | En kötü | Ek bellek | Kararlılık |
|---|---:|---:|---:|---:|---|
| Merge Sort | O(n log n) | O(n log n) | O(n log n) | O(n) | Kararlı |
| Heap Sort | O(n log n) | O(n log n) | O(n log n) | O(1) | Kararlı değil |
| Puan hesaplama | O(n) | O(n) | O(n) | O(1) | Uygulanmaz |
| Sıralı mı kontrolü | O(n) | O(n) | O(n) | O(1) | Uygulanmaz |

Merge Sort için ek bellek, `n` adet `Call` tamponu ve O(log n) özyineleme yığınından oluşur. Heap Sort'un C çekirdeği yerinde çalışır. Python köprüsünün `ctypes` girdi/çıktı dönüşümü ise her iki yöntemde de Python tarafında O(n) bellek kullanabilir; bu katman C algoritmasının kuramsal ek alanından ayrıdır.

## Deney koşulları ve sonuçlar

[Güncel analiz](analiz.md) deney ortamını, her boyutun tekrar sayısını ve sonuçların yorumunu içerir. [Ölçümler](../benchmarks/results/sort_results.csv) ve [süre ile bellek grafiği](../benchmarks/results/sort_benchmark.png) aynı deneyden üretilir.

## Varsayılan algoritma seçimi

Simülasyonda varsayılan olarak Merge Sort seçilir. Eşit puandaki çağrıların geliş sırasını koruması, kuyruk davranışını daha öngörülebilir ve adil kılar. 50.000 rastgele ihbarda yöntem başına üç pakette beşer zamanlama yapıldı. Ölçülen süreler ve değişkenlik [ölçeklenebilirlik analizinde](analiz.md#ölçeklenebilirlik) verilmiştir. Belleğin kısıtlı olduğu veya kararlılığın gerekli olmadığı kullanımda Heap Sort, C çekirdeğinde O(1) ek alan seçeneği sunar.
