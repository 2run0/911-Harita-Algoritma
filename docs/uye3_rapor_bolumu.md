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

## Deney koşulları ve ölçüm yöntemi

- CPU: Intel64 Family 6 Model 158 Stepping 10, GenuineIntel
- İşletim sistemi: Windows 11 (10.0.26300)
- Python: 3.12.6; derleyici: MinGW-w64 GCC 16.2.0
- Derleme: `-O2 -Wall -Wextra -std=c11 -shared`
- Sabit tohum: 42; boyutlar: 100, 1.000, 5.000, 10.000 ve 50.000; her algoritma/boyut için 5 tekrar
- C süreleri `bench_sort` ile ölçülür. Girdi kopyalama ölçülen aralığın dışında kalır.
- Bellek sütunu, köprü/sıralama çağrısı sırasında Python `tracemalloc` tepe değeri ile algoritmanın teorik C yardımcı alanını toplar. C Merge Sort alanı `n × sizeof(Call)`, C Heap Sort alanı 0 byte olarak hesaplanmıştır.
- Kararlılık ihlali, eşit puan grubunda çıktıdaki komşu iki kaydın girişteki göreli sırasının tersine dönme sayısıdır.

Ham tekrarlar `../benchmarks/out/sort_results.csv`, makine/derleyici bilgisi `../benchmarks/out/env.txt` dosyasındadır.

## Sonuçlar

| İhbar sayısı | Merge Sort ort. (ms) | Heap Sort ort. (ms) | Merge ek bellek ort. (byte) | Heap ek bellek ort. (byte) | Merge ihlal | Heap ihlal |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 0.005780 | 0.005120 | 52.267 | 46.530 | 0 | 6 |
| 1.000 | 0.065600 | 0.050100 | 578.981 | 546.285 | 0 | 142 |
| 5.000 | 0.475120 | 0.469040 | 2.924.239 | 2.763.666 | 0 | 1.787 |
| 10.000 | 1.380020 | 0.823940 | 5.868.647 | 5.548.074 | 0 | 3.827 |
| 50.000 | 6.225540 | 7.395520 | 30.322.967 | 28.722.394 | 0 | 20.043 |

Bu beş tekrarın ortalamasında iki algoritma da 50.000 kayıt eşiğinde 100 ms’nin altında kaldı. Heap Sort 100–10.000 kayıt aralığında daha hızlı; bu çalıştırmada 50.000 kayıtta Merge Sort daha hızlı ölçüldü. Süreler her çalıştırmada donanım yükü ve zamanlama nedeniyle değişebilir; arayüzdeki değerler de canlı ölçümdür. Bellek sütunu Python köprüsü payını da içerdiğinden Heap Sort için sıfır çıkmaz; C algoritmasının kendi ek alanı kuramsal olarak sıfırdır. Sabit tohumdaki eşit puan kümelerinde Merge Sort hiçbir sıra ihlali üretmezken Heap Sort ihlal sayısı kayıt sayısıyla büyümüştür. Arayüz benchmark'ı aynı beş tekrar yöntemini kullanır.

![112 ihbarlarında sıralama süresi](../benchmarks/out/sort_time.png)

![112 ihbarlarında ek bellek](../benchmarks/out/sort_memory.png)

## Varsayılan algoritma seçimi

Simülasyonda varsayılan olarak Merge Sort seçilir. Eşit puandaki çağrıların geliş sırasını koruması, kuyruk davranışını daha öngörülebilir ve adil kılar. Ölçülen süre 50.000 ihbarda da hedefin altında kalmıştır. Belleğin kısıtlı olduğu veya kararlılığın gerekli olmadığı kullanımda Heap Sort, C çekirdeğinde O(1) ek alan seçeneği sunar.
