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

CSR grafı O(V+E) alan kaplar. Yol adları her bağlantı için bir başvuruyla saklanır. Elle yol seçiminde gelen bağlantıların dizini ilk kullanımda O(V+E) zamanda kurulur ve yeniden kullanılır. Sonraki seçimlerde en fazla dört kavşağın giriş ve çıkışları taranır. Yol değişikliği sonrası araçların yeniden rotalanması bu seçim maliyetine dahil değildir. A* için katsayı, yuvarlanmış değerler de dahil her bağlantıda tahmini maliyetin gerçek maliyeti aşmamasını sağlar. Birden fazla başlangıç için toplu Dijkstra sonuçları s kaynakta O(sV) alan tutar. Ayrı rota önbelleğinde saklanan yol ve ziyaret listeleri bu sınıra dahil değildir.

Canlı seçimde W = k müsait ekip sayısıdır. Çağrı ağırlığı gereken ekip sayısıdır. Yol maliyetleri hazırken her çağrının en çok k ekip seçeneğini sıralamak O(nk log(k+1)), aday listelerini saklamak O(nk) gerektirir. Artırma yolu aramasında bir aday için en fazla k ekip üzerinden yeniden eşleştirme denenir. En kötü durumda O(nk²) zaman, ek O(k) arama alanı kullanılır. Seçimden sonra adayları sıralama O(n log n) tutar. [Karar kuralları](dispatch_model.md)

## Deney düzeni

Proje kökünde `python benchmarks/run_all.py` C motorunu derler, deneyleri sırayla yürütür ve sonuçları yeniler. [Ortam kaydı](../benchmarks/results/environment.json) işletim sistemi, CPU, Python, GCC ve dosya özetlerini içerir. Bu ölçümde Windows 11, Python 3.12.6 ve GCC 16.2.0 kullanıldı. Derleme seçenekleri `-O2 -Wall -Wextra -std=c11 -shared`. C çekirdeğinin sıralama, arama, rota ve kapasiteye göre atama deneylerinde her yöntem aynı girdi üzerinde üç paket çalıştırır. CSV'deki `tekrar` bir paketteki çalıştırma sayısı, `paket` ise paket sayısıdır. Her satırda yöntem başına toplam çalıştırma sayısı bu iki değerin çarpımıdır. Süre, paket başına elde edilen ortalamaların aritmetik ortalamasıdır. `_sd` sütunları bu üç ortalamanın örnek standart sapmasını milisaniye cinsinden gösterir. Doğrulama ve bellek denetimi için yapılan ek çağrılar zamanlama tekrarlarına dahil edilmez.

| Girdi boyutu | Sıralama | Arama | Sentetik rota |
|---|---:|---:|---:|
| 100 | 3 × 300 = 900 | 3 × 80 = 240 | 3 × 100 = 300 |
| 1.000 | 3 × 60 = 180 | 3 × 80 = 240 | 3 × 30 = 90 |
| 5.000 | 3 × 20 = 60 | 3 × 25 = 75 | 3 × 15 = 45 |
| 10.000 | 3 × 10 = 30 | 3 × 25 = 75 | 3 × 10 = 30 |
| 50.000 | 3 × 5 = 15 | 3 × 8 = 24 | 3 × 5 = 15 |

Aramada bir çalıştırma 250 sorgu içerir. Kapasiteye göre atamada 20, 50, 100, 250, 500 ve 1.000 çağrı için yöntem ve veri ailesi başına sırasıyla 240, 240, 120, 60, 30 ve 15 çalıştırma yapılır. Kriz ve küçük atama deneylerinde tekrarlar farklı tohumlardan gelir. Bu iki deneyde standart sapma koşular arasındaki değişimi gösterir.

- [Sıralama](../benchmarks/results/sort_results.csv) için tohum 42. Her boyutta rastgele, azalan, artan, eşit puanlı, neredeyse sıralı ve %80 kritik girdiler üretilir. Neredeyse sıralı girdide azalan dizide n/100 çift yer değiştirir. Grafik rastgele girdiyi, CSV altı dağılımı kapsar. C süre ölçümü dışında Python tepe tahsisi tracemalloc ile ölçülür. Buna teorik C tamponu eklenir. Sonuç tüm işlemin fiziksel bellek ölçümü değildir.
- [Arama](../benchmarks/results/search_results.csv) için aynı boyutlarda tohum 2026+n, çalıştırma başına 250 sorgu ve yaklaşık %85 isabet kullanılır. Sorgular iki yönteme aynı sırada verilir. Sıralı dizi hazırsa O(q log n), ilk hazırlıkla O(n log n + q log n), doğrusal aramada O(qn) süre gerekir. Saf arama ek dizi ayırmaz. Sırala ve ara deneyindeki n × sizeof(Call) kopya alanı hesaplanır. Kopyalama süre dışında, sıralama süre içindedir.
- [Rota](../benchmarks/results/pathfinding_results.csv) için yön bilgisine göre oluşturulan mesafe grafında Yenimahalle, Ankara Merkez ve beş sentetik boyut kullanılır. Ankara'da sabit 4056 → 25233 rotasına ek olarak tohum 317 ile on çift seçilir. Merkez Ankara'daki 11 çiftin her birinde yöntem başına 3 × 10 = 30 ölçüm yapılır. Böylece Dijkstra ve A* için ayrı ayrı 330 çalıştırma elde edilir. Yenimahalle'de tek çift için yöntem başına 3 × 30 = 90 ölçüm yapılır. Sentetik ızgaraların tohumu 317+n'dir. Maliyet farkı en çok 0,0001 metre ise ulaşılabilir yollar eşit sayılır. Bellek C çalışma dizilerinin boyutuna dayanır. Canlı simülasyon dakika, bu deney metre kullanır.
- [Atama](../benchmarks/results/dispatch_results.csv) için 20–1.000 değişken maliyetli çağrı, rastgele ve Greedy'nin zorlandığı iki veri ailesi kullanılır. Temel tohum 2026+n, ikinci ailede ek 999'dur. DP tablosu kapasiteyle büyüdüğü için üst boyut 1.000'dir. C ek alanı Greedy için 16n, DP için (W+1)(8+n) bayttır. Optimumdan yüzde uzaklık 100 × (DP − Greedy) / DP ile hesaplanır. DP sıfırken fark sıfır alınır.
- [Kriz](../benchmarks/results/crisis_results.csv) deneyinde üç senaryo, merkez başına bir ekip, 12 dk başlangıç sınırı ve 60 sanal dakikalık pencere kullanılır. İlk dalga için 2026–2035 tohumları kullanılır. 12. ve 24. dakikalardaki çağrılar ilk tohuma 77 eklenerek oluşturulan ikinci plandan alınır. Her çifte aynı yollar ve çağrılar verilir. Atama, rota ve sıralama ayrı ayrı değiştirilir. Her ayarda 10 akış vardır. [Özet](../benchmarks/results/crisis_summary.csv) aritmetik ortalama ve örnek standart sapmasını içerir. Varış olmayan koşular varış süresi ortalamasından çıkarılır. Her koşu eşit ağırlıktadır. Her çağrı 1–3 ekip gerektirir. Varış ortalaması yalnızca gerekli tüm ekiplerin ulaştığı çağrıları kapsar. Kritik bekleyenler önceliği 5 olanlardır. Atanan ve tamamlanan puan, bekleme bonusu hariç öncelik toplamının 100 katıdır.

## Ölçeklenebilirlik

Aşağıdaki tablo aynı makinedeki kayıtlı koşuda 10.000 girdiden 50.000 girdiye geçişi gösterir. Sıralamada rastgele girdi, aramada aynı sayıda sorgu, rotada sentetik ızgara kullanıldı.

| İşlem | 10.000 (ms) | 50.000 (ms) | Süre oranı |
|---|---:|---:|---:|
| Merge Sort | 1,481 | 12,537 | 8,46 kat |
| Heap Sort | 1,414 | 12,578 | 8,89 kat |
| Doğrusal arama | 1,140 | 8,660 | 7,60 kat |
| Hazır dizide ikili arama | 0,0150 | 0,0391 | 2,60 kat |
| Dijkstra | 1,188 | 7,565 | 6,37 kat |
| A* | 0,370 | 2,761 | 7,45 kat |

- Sıralamada n log₂ n ifadesi yaklaşık 5,87 kat artar. Ölçümde 50.000 kayıtta Merge için 12,537 ± 2,301 ms, Heap için 12,578 ± 0,880 ms elde edildi. Üç paket ve tek makineyle bu farkın her girdide korunacağı söylenemez. Bellek erişim düzeni ve sistem yükü süreyi etkileyebilir. Önbellek isabetleri ölçülmediği için farkı tek bir nedene bağlamak mümkün değildir. Merge tamponu 312,5 KiB'den 1.562,5 KiB'ye çıkar. Heap çekirdeğinin ek alanı sabit kalır.
- Doğrusal aramanın sorgu başına ortalama adım sayısı 5.635'ten 27.689'a, ikili aramanınki 12,37'den 14,70'e çıkar. Sıralı dizi yeniden kullanıldıkça hazırlık maliyeti daha çok sorguya yayılır.
- Izgarada bağlantı sayısı 39.600'den 199.104'e, çalışma dizilerinin alanı yaklaşık 322 KiB'den 1.611 KiB'ye çıkar. A* 50.000 düğümde 5.345, Dijkstra 30.936 düğüm taramıştır. Her boyutta başlangıç ve hedef değiştiği için zaman oranı yalnızca graf büyümesini ölçmez.
- Rastgele atama deneyinde n 500'den 1.000'e, W 1.093'ten 2.205'e yükselir. DP'nin ek alanı 542,73 KiB'den 2.171,53 KiB'ye çıkar. İki boyutun birlikte büyümesi yaklaşık dört kat alan gerektirir. Greedy'nin ek alanı yaklaşık iki katına çıkar. Kesin yöntemde sekiz çağrı için en fazla 256 alt küme vardır. Her ek çağrı olası alt küme sayısını ikiye katlar.
- Bu ölçümler tek tek algoritmaların maliyetini gösterir. 50.000 bekleyen çağrı sınırı bir kuyruk kapasitesidir. Uygulamanın o yükte belirli bir ekran yenileme hızını koruyacağı sonucuna varılamaz.

## Bulgular

- 50.000 rastgele çağrıda Merge 12,537 ms, Heap 12,578 ms sürdü. İkisi de doğru sıraladı. Merge eşit puanların sırasını korudu. Heap için 20.060 komşu sıra ihlali görüldü. Kararsızlık sıralama hatası değildir.
- 50.000 eşit puanlı çağrıda Heap 0,812 ms, Merge 4,175 ms sürdü. Heap 49.998 sıra ihlali üretti. Eşit puanlarda geliş sırası korunacaksa Merge tercih edilir.
- 50.000 kayıtta 250 sorgu doğrusal aramada 8,660 ms, hazır sıralı dizide ikili aramada 0,039 ms sürdü. Sıralama dahil ikili arama 25,683 ± 6,146 ms sürdü. Sıralı veri yeniden kullanıldığında hazırlık maliyeti tekrarlanmaz.
- Ankara Merkez'deki 11 çiftte maliyetler eşitti. Sabit rotada iki yöntem de 8.176,69 m buldu. A* 6.693, Dijkstra 27.198 kavşak taradı. %75,39 azalma bu rotaya aittir.
- 1.000 rastgele çağrıda Greedy 147.378, DP 147.409 puan aldı. Fark %0,021 iken 20 çağrılık zor örnekte %10,735 oldu. Greedy'nin kaybı girdi dağılımına bağlıdır.

Kriz deneyinde toplam tamamlanan görev sayısı, tamamlanan öncelik puanı ve kalan kritik çağrı sayısı birlikte değerlendirilir. Tabloda her hücrede önce Greedy, sonra Knapsack için 10 koşunun ortalaması ± örnek standart sapması verilmiştir.

| Senaryo | Tamamlanan | Tamamlanan puan | Kritik bekleyen |
|---|---:|---:|---:|
| deprem_merkez | 35,9 ± 2,6 / 36,1 ± 2,1 | 13550,0 ± 1006,9 / 13660,0 ± 814,0 | 7,5 ± 2,7 / 7,7 ± 2,7 |
| zincirleme_kaza | 32,7 ± 2,7 / 32,2 ± 2,3 | 12060,0 ± 844,9 / 11990,0 ± 868,5 | 1,6 ± 1,0 / 1,8 ± 1,2 |
| sanayi_yangini | 31,4 ± 4,4 / 31,7 ± 4,7 | 11090,0 ± 1540,2 / 11220,0 ± 1588,0 | 9,3 ± 3,5 / 9,4 ± 3,4 |

### Aynı tohumda tamamlanan görev puanı

Her eşleşmede Knapsack puanından Greedy puanı çıkarıldı. Farklar aynı afet ve aynı çağrılar üzerinden hesaplandı.

| Senaryo | Greedy önde | Eşit | Knapsack önde | Fark ortalaması ± örnek standart sapma |
|---|---:|---:|---:|---:|
| Deprem | 3 | 4 | 3 | +110 ± 384,3 |
| Zincirleme kaza | 4 | 5 | 1 | −70 ± 141,8 |
| Sanayi yangını | 2 | 4 | 4 | +130 ± 226,3 |

Depremde her yöntem üçer kez öne geçmiştir. Knapsack iki koşuda 900 ve 700 puanlık üstünlük sağlayarak ortalamayı yükseltmiştir. Bu on koşu tüm afetlerde tek bir yöntemin üstün olduğu sonucunu desteklemez.

### Bekleme ve eşit puanlar

Bekleme süresi çağrının gelişinden ekip atamasına kadar ölçülür. Atanmamış çağrılarda gözlem sonuna dek geçen süre alınır. Böylece her çağrı bir kez sayılır. Bekleme sekmesi tüm çağrıların gözlenen ortalamasını, koşu başına en uzun beklemeyi ve en az 15 dakika beklemiş çağrı sayısını gösterir. Operasyon ekranındaki atama ortalaması yalnız atanan çağrıları içerir.

Eşit puanlı komşu çağrılarda büyük kimlik önce gelirse bir sıra ihlali sayılır. Kimlikler geliş sırasıyla artar. Bu denetim her adımda ilk sıralamadan sonra yapılır. Bir çift birden fazla adımda sayılabilir. Sayı tekil çağrı sayısını ifade etmez.

| Senaryo | Heap / Merge ortalama bekleme (dk) | Heap / Merge ≥15 dk bekleyen | Heap / Merge sıra ihlali |
|---|---:|---:|---:|
| Deprem | 31,32 / 30,91 | 46,8 / 46,6 | 696,9 / 0 |
| Zincirleme kaza | 21,51 / 21,55 | 24,7 / 24,8 | 270,8 / 0 |
| Sanayi yangını | 25,72 / 25,70 | 31,4 / 31,1 | 380,0 / 0 |

Her hücre 10 koşunun ortalamasıdır. Her iki sıralamada da en uzun gözlenen bekleme 60 dakikalık pencere sınırına ulaşmıştır. Merge eşit puanlarda geliş sırasını korumuştur. Ortalama bekleme farkı üç senaryoda da yarım dakikadan küçüktür.

Tek adımda yüksek puanlı çağrıları seçmek bütün senaryoda en fazla görevin tamamlanmasını garanti etmez.

## Küçük atamalarda kesin çözümle karşılaştırma

[Dört ekipli deney](../benchmarks/results/small_dispatch_summary.csv) her boyutta 30 tohumla (2026–2055) 2–8 çağrı üretir. Üç ekip ortak bölgeye, biri yalnız uzak bölgeye ulaşır. Ortak bölgedeki çağrılar 1–3, uzak bölgedekiler bir ekip ister. Her tohumda yöntemler aynı çağrıları alır. Çalışma sırası dönüşümlüdür. Önce kritik çağrı sayısı, eşitlikte puan en yüksek olmalıdır. Yüzde fark yalnız kritik sayısı eşitse ve en iyi puan pozitifse hesaplanır. Kritik kayıp ayrıca sayılır.

| Yöntem | Optimuma ulaşan örnek | 8 çağrıda ortalama puan | 8 çağrıda süre (ms) |
|---|---:|---:|---:|
| Greedy | 199/210 | 1146,03 | 0,2502 |
| Knapsack | 201/210 | 1172,77 | 0,2495 |
| Kesin | 210/210 | 1212,90 | 2,6388 |

Süre seçim, yardımcı sıralama ve ekip eşleştirme sürelerinin toplamıdır. Rota, puan hazırlığı ve doğrulama hariçtir. Kesin yöntem aynı alt küme denetimini referansla paylaşır. Bu satır seçilen optimumun ekiplere atanabildiğini kontrol eder. Bağımsız [doğruluk testi](../tests/test_experiments.py) aynı 210 girdide her çağrı için boş ekip kombinasyonlarını deneyerek her dolu ekip kümesinin en iyi puanını saklar. Bu denetim Hall koşulunu kullanmaz. Greedy ve Knapsack C köprüsünü, kesin seçim Python kodunu kullanır. Kapasiteye göre en yüksek puanı bulan Knapsack, ekiplerin erişebileceği bölgeler farklı olduğunda puan kaybedebilir.

## Gerçek bellek ölçümü

`psutil` işletim sisteminden sürecin fiziksel bellekte bulunan sayfalarının büyüklüğünü (RSS) okur. [Kriz kayıtları](../benchmarks/results/memory_results.csv) her A/B çiftinin öncesinde ve sonrasında alınan örnekleri içerir. Harita ve ortak graf belleğe yüklüdür. İşlem aynı süreçte devam ettiğinden bellek yöneticisinin tuttuğu alan da sayılır. İki örneğin farkı tek bir algoritmanın maliyetini veya anlık tepeyi vermez. 1 MiB = 1.048.576 bayttır.

Arayüzdeki canlı değer ayrı bir sürece, açık komuta merkezine aittir. Windows'ta işletim sisteminin sunduğu en yüksek çalışma kümesi de gösterilir. Algoritma tamponlarının teorik boyutları ayrı tutulur.

## Harita katmanları ve yardımcı veri yapıları

[Planlama kodu](../python_app/planning.py) çok kaynaklı Dijkstra ile her hizmet için 15 dakikaya kadar erişimi hesaplar. Python standart kütüphanesindeki `heapq` öncelik kuyruğudur. `heappush` ve `heappop` en düşük maliyeti seçmeye yarar. Kaynakları başlatma, eski maliyetleri eleme, kenar gevşetme ve süre sınırı proje kodunda uygulanır. C rota deneyleri kendi ikili yığınını kullanır.

`Counter` aynı kavşaktaki çağrıların sayısını ve ısı haritası hücrelerinin yoğunluğunu tek geçişte toplar. `sorted` kapsama dışındaki adayları önce azalan talebe, eşitlikte kavşak numarasına göre sıralar. Böylece aynı veride aynı adaylar denenir. En fazla 24 adayın her biri için beş dakikalık ek kapsam hesaplanır. Seçilen aday bu liste için en yüksek ek kapsama sahiptir. Tüm şehir için optimum garantisi yoktur.

V kavşak, E yönlü yol, n çağrı ve m farklı aday için hizmet başına beklenen hazırlık süresi O(n + m log(m+1)), taramalar O((1 + min(m,24)) (V+E) log(V+1)) zaman alır. Adaylar sırayla değerlendirilir. Ek alan O(V+E+n) olur. Arka plan görevi değişebilir yol ağırlıklarını kopyalar. Bu kopya O(E) zaman ve alan gerektirir. Harita ölçümleri motor toplamından ayrı gösterilir.

## Doğruluk ve hazır araçlar

C dosyaları sıralama, arama, yığın, graf ve kaynak seçimi mantığını uygular. Python tarafında kullanılan yardımcı araçların görevleri aşağıdadır.

- `sorted` uygun ekipleri süreye ve kimliğe göre deterministik sıralar. `min` en kısa uygun süreyi bulur. Deney girdisini sıralı hazırlayan `list.sort` ölçümden önce çalışır.
- [Afet planı oluşturulurken](../python_app/scenarios.py) iç bölgede uygun kavşak yoksa `sorted` kavşakları merkeze olan uzaklığın karesine göre sıralar. Böylece küçük haritalarda da yakın kavşaklardan çağrı üretilebilir. İç ve dış yol adayları sabit tohumla karıştırılır. `list.sort` ana yolları önceye alırken eşit sınıftaki yolların karıştırılmış sırasını korur. Bu işlem, karşılaştırılan yöntemlere aynı yol kapanmalarını ve yoğunlukları vermek için plan başına bir kez yapılır. Plan hazırlama süresi simülasyon adımlarına ve C sıralama deneylerine dahil edilmez.
- `bisect_right` animasyonda birikimli yol süreleri üzerinden aracın bulunduğu kenarı O(log n) sürede bulur. Çağrı arama deneyinde C uygulamaları çalışır.
- `ctypes` C motoruna veri aktarır. PyQt6 ekranı ve olay döngüsünü, Matplotlib grafikleri, gzip ve JSON harita dosyalarını yönetir.
- `random` aynı girdileri sabit tohumla yeniden üretir. `statistics` tekrarların ortalama ve örnek standart sapmasını hesaplar. `tracemalloc` Python tahsislerini ayrı bir geçişte izler.

### Canlı sürelerin yorumu

Adım süresi araç hareketi, puanlama, aday hazırlığı, rota, seçim, eşleştirme ve küçük örnek doğrulamasını kapsar. Girdi süresi, adım dışında motora verilen çağrıların eklenmesi ve sıralanması ile yol değişikliklerini ve bunların yol açtığı rota hesaplarını kapsar. İç içe çağrılarda yalnız dış işlemin süresi toplama eklenir. Motor toplamı adım ve girdi sürelerinin toplamıdır. Arayüz çizimi, senaryo planı üretimi ve bekleme süreleri hariçtir. Yöntem tablosundaki satırlar kapsamlarına göre ayrılır. Rota toplamı iki kapsamı da içerir. A/B ekranındaki sıra, seçim ve rota toplamı yalnız adım içindeki işlemleri kapsar. Ana sıralama ve seçim süreleri Python ile C arasındaki veri aktarımını içerir. Kesin seçim Python'da çalışır. Hazırlık süresinden ölçülen rota ve ana sıralama süreleri çıkarılır. Eşleştirme öncesindeki yardımcı Merge ayrı ölçülür. Toplu Dijkstra için her yeni kaynak hesabı bir çalıştırma, aynı diziden sonraki okumalar önbellek isabetidir.

[Mevcut doğruluk kontrolleri](../tests) küçük grafların elle hesaplanan sonuçlarını, ulaşılamayan hedefi, sıralama ve arama sonuçlarını ve küçük atama örneklerinde tüm alt kümeleri karşılaştırır. DP'nin Greedy'den düşük olmaması tek başına optimumluk kanıtı değildir. Deneylerdeki sayısal sütunlar ilgili çalıştırmanın çıktılarıdır. Test paketi ayrı olarak `python -m unittest discover -s tests -v` ile çalıştırılır.
