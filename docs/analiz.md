# Algoritmalar, deney düzeni ve çözüm kalitesi

## Zaman ve ek bellek

n kayıt sayısı, q sorgu sayısı, V kavşak sayısı, E yönlü bağlantı sayısı, W tam sayı kapasitesidir. Sınırlar C çekirdeğinin en kötü durumunu gösterir. Girdi, çıktı ve Python dönüşümleri ayrıca değerlendirilir.

| İşlem | Zaman | Ek bellek | Gerekçe |
|---|---|---|---|
| Linear Search | O(n) | O(1) | Son kayda kadar ilerleyebilir. |
| Binary Search | O(log n) | O(1) | Kimliğe göre sıralı dizide kalan aralık her adımda yarıya iner. |
| Merge Sort | O(n log n) | O(n) | Her düzeyde doğrusal birleştirme, ortak tampon ve O(log n) çağrı yığını kullanır. |
| Heap Sort | O(n log n) | O(1) | Yerinde yığın kurar ve kökü döngüyle aşağı indirir. |
| Dijkstra | O((V+E) log V) | O(V) | Negatif olmayan ağırlıklar, düğüm başına tek yığın kaydı ve anahtar azaltma kullanır. |
| A* | O((V+E) log V) | O(V) | Tutarlı sezgisel altında aynı sınır geçerlidir. Haversine katsayısı her kenarın maliyet / kuş uçuşu mesafe oranıyla üstten sınırlanır. |
| Greedy | O(n log n) | O(n) | Oranları ve indisleri hesaplar, kararlı biçimde sıralar ve tarar. |
| 0/1 Knapsack | O(n(W+1)) | O(n(W+1)) | Ters yönde güncellenen W+1 değer ve seçimleri geri almak için n × (W+1) bayt kullanır. W sayısal kapasite olduğundan sözde polinomdur. |

CSR grafı O(V+E) alan kaplar. A* için katsayı, yuvarlanmış değerler de dahil her bağlantıda tahmini maliyetin gerçek maliyeti aşmamasını sağlar. Birden fazla başlangıç için toplu Dijkstra sonuçları s kaynakta O(sV) alan tutar. Ayrı rota önbelleğinde saklanan yol ve ziyaret listeleri bu sınıra dahil değildir.

Canlı seçimde W = k müsait ekip sayısıdır. Çağrı ağırlığı gereken ekip sayısıdır. Yol maliyetleri hazırken her çağrının en çok k ekip seçeneğini sıralamak O(nk log(k+1)), aday listelerini saklamak O(nk) gerektirir. Artırma yolu aramasında bir aday için en fazla k ekip üzerinden yeniden eşleştirme denenir. En kötü durumda O(nk²) zaman, ek O(k) arama alanı kullanılır. Seçimden sonra adayları sıralama O(n log n) tutar. [Karar kuralları](dispatch_model.md)

## Deney düzeni

Proje kökünde `python benchmarks/run_all.py` C motorunu derler, deneyleri sırayla yürütür ve sonuçları yeniler. [Ortam kaydı](../benchmarks/results/environment.json) işletim sistemi, CPU, Python, GCC ve dosya özetlerini içerir. Bu ölçümde Windows 11, Python 3.12.6 ve GCC 16.2.0 kullanıldı. Derleme seçenekleri `-O2 -Wall -Wextra -std=c11 -shared`. Sıralama, arama, rota ve atama için üç eşit tekrar grubunun ortalaması alınır. _sd sütunları üç grup ortalamasının örnek standart sapmasını milisaniye cinsinden gösterir. Her satırdaki tekrar sayısı CSV'de yer alır. Tek makinedeki ortalamalar tüm sistemlere genellenemez.

- [Sıralama](../benchmarks/results/sort_results.csv) için tohum 42. Her boyutta rastgele, azalan, artan, eşit puanlı, neredeyse sıralı ve %80 kritik girdiler üretilir. Neredeyse sıralı girdide azalan dizide n/100 çift yer değiştirir. Grafik rastgele girdiyi, CSV altı dağılımı kapsar. 100, 1.000, 5.000, 10.000 ve 50.000 çağrı için sırasıyla 300, 60, 20, 10 ve 5 tekrar yapılır. C süre ölçümü dışında Python tepe tahsisi tracemalloc ile ölçülür. Buna teorik C tamponu eklenir. Sonuç tüm işlemin fiziksel bellek ölçümü değildir.
- [Arama](../benchmarks/results/search_results.csv) için aynı boyutlarda tohum 2026+n, paket başına 250 sorgu ve yaklaşık %85 isabet kullanılır. Sorgular iki yönteme aynı sırada verilir. Sıralı dizi hazırsa O(q log n), ilk hazırlıkla O(n log n + q log n), doğrusal aramada O(qn) süre gerekir. Saf arama ek dizi ayırmaz. Sırala ve ara deneyindeki n × sizeof(Call) kopya alanı hesaplanır. Kopyalama süre dışında, sıralama süre içindedir.
- [Rota](../benchmarks/results/pathfinding_results.csv) için yön bilgisine göre oluşturulan mesafe grafında Yenimahalle, Ankara Merkez ve beş sentetik boyut kullanılır. Ankara'da sabit 4056 → 25233 rotasına ek olarak tohum 317 ile on çift seçilir. Her çift on kez ölçülür. Sentetik ızgaraların tohumu 317+n'dir. Maliyet farkı en çok 0,0001 metre ise ulaşılabilir yollar eşit sayılır. Bellek C çalışma dizilerinin boyutuna dayanır. Canlı simülasyon dakika, bu deney metre kullanır.
- [Atama](../benchmarks/results/dispatch_results.csv) için 20–1.000 değişken maliyetli çağrı, rastgele ve Greedy'nin zorlandığı iki veri ailesi kullanılır. Temel tohum 2026+n, ikinci ailede ek 999'dur. DP tablosu kapasiteyle büyüdüğü için üst boyut 1.000'dir. C ek alanı Greedy için 16n, DP için (W+1)(8+n) bayttır. Optimumdan yüzde uzaklık 100 × (DP − Greedy) / DP ile hesaplanır. DP sıfırken fark sıfır alınır.
- [Kriz](../benchmarks/results/crisis_results.csv) deneyinde üç senaryo, merkez başına bir ekip, 12 dk başlangıç sınırı ve 60 sanal dakikalık pencere kullanılır. İlk dalga tohumu 2026, 12. ve 24. dakika ek çağrıları için 2103'tür. Her çifte aynı yollar ve çağrılar verilir. Atama, rota ve sıralama ayrı ayrı değiştirilir. Her ayar tek deterministik akıştır. Her çağrı 1–3 ekip gerektirir. Varış ortalaması yalnızca gerekli tüm ekiplerin ulaştığı çağrıları kapsar. Kritik bekleyenler önceliği 5 olanlardır. Atanan ve tamamlanan puan, bekleme bonusu hariç öncelik toplamının 100 katıdır.

## Bulgular

- 50.000 rastgele çağrıda Merge 5,761 ms, Heap 7,639 ms sürdü. İkisi de doğru sıraladı. Merge eşit puanların sırasını korudu. Heap için 20.060 komşu sıra ihlali görüldü. Kararsızlık sıralama hatası değildir.
- 50.000 eşit puanlı çağrıda Heap 0,555 ms, Merge 1,911 ms sürdü. Heap 49.998 sıra ihlali üretti. Eşit puanlarda geliş sırası korunacaksa Merge tercih edilir.
- 50.000 kayıtta 250 sorgu doğrusal aramada 3,881 ms, hazır sıralı dizide 0,020 ms, sıralama dahil 4,717 ms sürdü. İlk pakette doğrusal arama daha hızlıydı. Sıralı veri yeniden kullanıldığında hazırlık maliyeti tekrarlanmaz.
- Ankara Merkez'deki 11 çiftte maliyetler eşitti. Sabit rotada iki yöntem de 8.176,69 m buldu. A* 6.693, Dijkstra 27.198 kavşak taradı. %75,39 azalma bu rotaya aittir.
- 1.000 rastgele çağrıda Greedy 147.378, DP 147.409 puan aldı. Fark %0,021 iken 20 çağrılık zor örnekte %10,735 oldu. Greedy'nin kaybı girdi dağılımına bağlıdır.
Kriz deneyinde toplam tamamlanan görev sayısı, tamamlanan öncelik puanı ve kalan kritik çağrı sayısı birlikte değerlendirilir. Aşağıdaki çiftlerde ilk değer Greedy, ikinci değer Knapsack sonucudur.

| Senaryo | Tamamlanan | Tamamlanan puan | Kritik bekleyen |
|---|---:|---:|---:|
| deprem_merkez | 40 / 40 | 14700 / 14400 | 9 / 9 |
| zincirleme_kaza | 34 / 34 | 12800 / 12800 | 2 / 3 |
| sanayi_yangini | 23 / 23 | 7900 / 7900 | 16 / 16 |

Tek adımda yüksek puanlı çağrıları seçmek bütün senaryoda en fazla görevin tamamlanmasını garanti etmez.

## Doğruluk ve hazır araçlar

C dosyaları sıralama, arama, yığın, graf ve kaynak seçimi mantığını uygular. Python tarafında kullanılan yardımcı araçların görevleri aşağıdadır.

- `sorted` uygun ekipleri süreye ve kimliğe göre deterministik sıralar. `min` en kısa uygun süreyi bulur. Deney girdisini sıralı hazırlayan `list.sort` ölçümden önce çalışır.
- `bisect_right` animasyonda birikimli yol süreleri üzerinden aracın bulunduğu kenarı O(log n) sürede bulur. Çağrı arama deneyinde C uygulamaları çalışır.
- `ctypes` C motoruna veri aktarır. PyQt6 ekranı ve olay döngüsünü, Matplotlib grafikleri, gzip ve JSON harita dosyalarını yönetir.
- `random` aynı girdileri sabit tohumla yeniden üretir. `statistics` tekrarların ortalama ve örnek standart sapmasını hesaplar. `tracemalloc` Python tahsislerini ayrı bir geçişte izler.

### Canlı sürelerin yorumu

Adım süresi araç hareketi, puanlama, aday hazırlığı, rota, seçim, eşleştirme ve küçük örnek doğrulamasını kapsar. Arayüz çizimi ve adım dışı senaryo kurulumu hariçtir. Aşama süreleri toplamın parçalarıdır. Ana sıralama ve seçim süreleri Python ile C arasındaki veri aktarımını içerir. Kesin seçim Python'da çalışır. Hazırlık süresinden ölçülen rota ve ana sıralama süreleri çıkarılır. Eşleştirme öncesindeki yardımcı Merge ayrı ölçülür. Toplu Dijkstra için her yeni kaynak hesabı bir çalıştırma, aynı diziden sonraki okumalar önbellek isabetidir.

[Mevcut doğruluk kontrolleri](../tests) küçük grafların elle hesaplanan sonuçlarını, ulaşılamayan hedefi, sıralama ve arama sonuçlarını ve küçük atama örneklerinde tüm alt kümeleri karşılaştırır. DP'nin Greedy'den düşük olmaması tek başına optimumluk kanıtı değildir. Deneylerdeki sayısal sütunlar ilgili çalıştırmanın çıktılarıdır. Test paketi ayrı olarak `python -m unittest discover -s tests -v` ile çalıştırılır.
