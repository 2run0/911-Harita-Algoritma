# BMT-317: 112 Acil Durum Çağrı, Kaynak Atama ve Dinamik Rota Optimizasyon Simülatörü

Ankara Merkez yol ağı üzerinde çalışan; performans kritik algoritmaların **C**, görselleştirme ve simülasyon arayüzünün **Python (PyQt6)** ile geliştirildiği acil durum yönetim simülatörü.

Windows'ta kurulumdan sonra [baslat.bat](baslat.bat) dosyasını çalıştırın. İlk kullanım için [kurulum adımlarını](#kurulum-ve-çalıştırma) izleyin.

## Depo düzeni

| Klasör | İçerik |
| --- | --- |
| [c_core/](c_core/) | Sıralama, arama, ekip atama ve rota algoritmaları ile ortak C arayüzü |
| [python_app/](python_app/) | Komuta paneli, simülasyon, harita ve C motoru bağlantısı |
| [data/](data/) | Ankara Merkez haritası, veri toplama betiği ve testlerde kullanılan Yenimahalle ağı |
| [tests/](tests/) | Algoritma, simülasyon ve arayüz testleri |
| [benchmarks/](benchmarks/) | Performans deneyleri ve [kayıtlı sonuçlar](benchmarks/results/) |
| [docs/](docs/) | [Deney analizi](docs/analiz.md), [atama modeli](docs/dispatch_model.md) ve [çağrı önceliklendirme](docs/uye3_rapor_bolumu.md) |

## Sistem mimarisi

- **C çekirdeği (`c_core/`):** Algoritmalar harici kütüphane kullanmadan C ile uygulanır ve paylaşımlı motor kitaplığı olarak derlenir.
- **Python katmanı (`python_app/`):** PyQt6 masaüstü arayüzü, harita ve simülasyon akışı; `ctypes` ile C motoru bağlantısı ve `matplotlib` benchmark grafikleri.
- **Veri (`data/`)** Ankara Merkez yol ağında 42.325 kavşak ve 75.324 yönlü kenar bulunur.

### Arayüz dosyaları

- [Komuta paneli](python_app/control_panel.py) çağrı listesini, simülasyon saatini ve kullanıcı işlemlerini yönetir. [Harita](python_app/operation_map.py) çizim ve kamera işlemlerini yürütür.
- [Katman işçisi](python_app/layer_worker.py) yol ağırlıklarının kopyası üzerinden kapsama alanlarını, yoğunluğu ve istasyon önerilerini hesaplar. Yeni bir ayar seçilirse önceki hesap ekrana uygulanmaz.
- [Analiz ekranı](python_app/analysis_panel.py), [ölçüm görevleri](python_app/analysis_workers.py) ve [grafikler](python_app/analysis_charts.py) ayrı dosyalardadır. Tema ayarları ve ortak bileşenler [ui_theme.py](python_app/ui_theme.py) ile [ui_widgets.py](python_app/ui_widgets.py) içindedir.

Bekleyen çağrılarda yol engeli varsa **Rota** sütunu açılır. **Gidiş yok** mevcut ekiplerden olay yerine ulaşılamadığını, **Dönüş yok** gidiş mümkünken merkeze dönüş bulunamadığını, **Yetersiz** ise gereken sayıda ekip için uygun rota bulunamadığını gösterir. **Sonuç** sekmesinde nedenlere göre çağrı sayıları yer alır.

## 3 kişilik iş bölümü

Her ekip üyesi kendi algoritma çiftinin **C implementasyonundan, Big-O analizinden, benchmark testlerinden ve rapor bölümünden** sorumludur.

| Üye | Algoritma sorumluluğu (C + benchmark + rapor) | Python / entegrasyon payı | Dal |
| --- | --- | --- | --- |
| **Üye 1: Rota ve Graf** | `c_core/pathfinding.c` — CSR graf, sıfırdan Min-Heap, **Dijkstra vs. A*** (Haversine); 100–50.000 düğüm testleri. | Harita üzerinde canlı rota ve taranan düğüm görselleştirmesi ([operation_map.py](python_app/operation_map.py)). | `feat/c-pathfinding` |
| **Üye 2: Kaynak Atama** | `c_core/dispatch.c` — **Greedy vs. 0/1 Knapsack DP**; 20–1.000 eşzamanlı ihbar ve optimal çözüme uzaklık analizi. | Tick tabanlı sanal saat, araç meşgullük döngüsü ve ihbar kuyruğu (`simulation.py`). | `feat/c-dispatch` |
| **Üye 3: Önceliklendirme** | `c_core/sorting.c` — **Merge Sort vs. Heap Sort**; 100–50.000 ihbar süre/bellek benchmark'ı ve grafik üretimi. | `c_bridge.py` (`ctypes` köprüsü), PyQt6 kontrol/kıyaslama paneli ve motor derleme betiği. | `feat/c-sorting-ui` |

> **Ortak sözleşme:** `c_core/engine.h` dosyasındaki fonksiyon imzaları ekipçe kullanılır; her üye kendi C dosyasını bu imzalara göre geliştirir.

## Kurulum ve çalıştırma

Python 3.10 veya üstü gerekir. Tam komuta merkezi için PyQt6, matplotlib ve GCC uyumlu bir C derleyicisi gerekir. Windows'ta MinGW-w64 GCC'yi PATH'e ekleyin.

```bash
# Python bağımlılıkları
python -m pip install -r requirements.txt

# C motorunu derle (ilk kurulumda)
python python_app/build_engine.py

# Tek komutla Merkez Ankara Haritası + 112 Sağ Komuta Panelini başlat
python python_app/control_panel.py
```

Windows'ta `baslat.bat`, C kaynakları değiştiğinde motoru yeniden derler ve C algoritmalarını ve tam Merkez Ankara haritasını içeren komuta merkezini (`python_app/control_panel.py`) açar. Varsayılan harita verisi `data/ankara_merkez.json.gz` dosyasından yüklenir.

## Test ve benchmark

```bash
# Tüm doğruluk testleri
python -m unittest discover -s tests -v

# C motorunu derle ve tüm deneyleri sırayla çalıştır
python benchmarks/run_all.py

# Tek tek çalıştırmak için
python benchmarks/sort_benchmark.py

# Diğer algoritma çiftleri
python benchmarks/search_benchmark.py
python benchmarks/pathfinding_benchmark.py
python benchmarks/dispatch_benchmark.py
python benchmarks/small_dispatch_benchmark.py
python benchmarks/crisis_benchmark.py
```

İsteğe bağlı yük kontrolü için `python benchmarks/ui_load.py` komutunu çalıştırın. Görünmeyen pencerede ölçülen kare hızı, ekrandaki yenileme hızından bağımsız çizim kapasitesidir. İşlemci süresi dört adım ve 15 harita çizimini kapsar.

Benchmark sonuçları `benchmarks/results/` dizininde tutulur; betiklerin tekrar sayısı ve veri boyutları algoritmaya göre değişir. Kaynak atama modelinin varsayımları ve sınırları için [`docs/dispatch_model.md`](docs/dispatch_model.md) dosyasına bakın.


## Deney özeti

**Analiz → Kriz karşılaştırması** grafiklerinde toplam öncelik puanı, atanan çağrıların öncelikleri toplamının 100 katıdır. İncelenen kavşak sayısında her rota aramasındaki ziyaretler sayılır. Grafiklerdeki yüzde farkı ilk yöntemden ikinciye değişimi gösterir. İlk değer sıfır ve ikinci değer farklıysa yüzde yerine çizgi görünür.

**Performans → Analizi Çalıştır → Süre, bellek ve grafikler** ile her boyutu ayrı inceleyebilirsiniz. Süreler milisaniye cinsindendir. Bellek sütunları sıralamada Python tepe tahsisi ve C tamponu tahminini, rotada C çalışma belleğini, atamada teorik ek alanı, aramada ek dizileri gösterir. **Deney özeti → Graf** kayıtlı 100, 1.000, 5.000, 10.000 ve 50.000 düğümlü sentetik deneyleri içerir. Canlı rota deneyi yüklü haritada çalışır.

**Analiz → Deney özeti** penceresi son toplu çalıştırmanın sonuçlarını açar. Kriz sekmesinde üç afet için 10 farklı tohumun ortalaması ve standart sapması yer alır. Bekleme sekmesi Heap ve Merge için kuyrukta geçirilen süreyi, 15 dakikaya ulaşan çağrıları ve eşit puanda geliş sırası ihlallerini karşılaştırır. Küçük atamalar sekmesinde Greedy, Knapsack ve kesin seçim aynı örneklerde karşılaştırılır. Bellek sekmesinin üst satırı açık uygulamanın RAM kullanımını saniyede bir yeniler. Alttaki tablo ayrı çalışan kriz deneyinin kayıtlı ölçümleridir. Canlı bellek ve toplu kriz deneyi için `psutil` gerekir.

**Kriz karşılaştırması** düğmesi hızlı gösterim için tek tohum kullanır. Tüm kayıtları güncellemek için `python benchmarks/run_all.py` çalıştırılır.

## Algoritmalar ve deneyler

Çağrı kimliği araması için C çekirdeği doğrusal ve ikili aramayı karşılaştırır. İkili aramanın sıralama maliyeti ayrıca ölçülür. Kriz ekranında Atama, Rota veya Sıralama seçilince yalnız o yöntem değişir. Tüm grup seçeneği üç yöntemi birlikte değiştirir.

- [Karmaşıklık, deney koşulları ve sonuçlar](docs/analiz.md)
- [Ekip seçimi ve yol kısıtları](docs/dispatch_model.md)
- [Ölçüm ortamı ve dosya özetleri](benchmarks/results/environment.json)

## Haritayı ve operasyonu inceleme

**Katmanlar** menüsünden hastane, itfaiye ve polis simgeleri ayrı ayrı gizlenebilir. Araç simgeleri, çağrılar ve yollar için görünürlük ayarları da buradadır. **Hizmet** menüsünde varsayılan seçim **Tümü** olur. Kapsama ve istasyon önerisi isteğe bağlı açılır. Birlikte görünümde yeşil sağlık, turuncu itfaiye, mavi polis içindir. Koyu işaretler 5, orta tonlar 10, açık tonlar 15 dakika içindeki erişimi gösterir. Tek hizmet seçildiğinde 5, 10 ve 15 dakika sırasıyla yeşil, mavi ve mor görünür. Katmanlar düğmesinin üzerine gelerek renkleri ve önerileri inceleyebilirsiniz.

- **Çağrı yoğunluğu** bu turdaki tüm çağrıları, tamamlananlar dahil, yaklaşık 600 metrelik hücrelerde sayar. Renkler en yoğun hücreye göre ölçeklenir.
- **Kapsama alanları** mevcut merkezlerden yönlü yollar üzerinden 5, 10 ve 15 dakika içinde ulaşılabilen kavşakları gösterir. Çok kaynaklı Dijkstra güncel trafik ve kapanmaları hesaba katar. Merkezde ekip hazır olduğu varsayılır.
- **İstasyon önerisi** beş dakika dışındaki çağrı kavşaklarından, mevcut merkezleri hariç tutarak en çok talep gören en fazla 24 adayı değerlendirir. Tek yeni merkez için ek olarak kapsanan çağrı sayısını en çok artıran adayı yıldızla gösterir. Eşitlikte ek çağrıların toplam yol süresi, ardından kavşak numarası kullanılır. **Öneriye git** menüsünden seçilen hizmetin aday kavşağına gidilir. Öneri filoyu değiştirmez. Her iki analizde de bir Dijkstra taraması en kötü durumda O((V+E) log V) zaman ve O(V+E) ek alan kullanır. Öneri için hizmet başına en fazla 24 ek tarama yapılır.
- **Yolu Kapat** modunda imlecin altında vurgulanan yol parçasına tıklayın. Çift yönlü bir yolun iki yönü de kapanır. **Yoğun Trafik** kapalı bir yolu açmaz.
- **Senaryo değişikliği** kapalı yolları korur. Canlı afet senaryoları yeni çağrıları, afet bölgesini ve trafik yoğunluğunu yükler. **Yolları Aç** yol kısıtlarını kaldırır, afet bölgesini ve dinamik trafik ayarını korur. **Sıfırla** operasyonu ve kısıtları temizler. Bağımsız kriz karşılaştırmasında iki yöntem aynı hazır yol kapanmalarıyla sınanır.
- **Dinamik trafik** açıldığında saat 07.30 başlangıcına göre 10 dakikalık dilimlerle ana yollar yavaşlar. Simüle edilen 08.00 ve 18.00 yoğunluklarında yol süresi 1,8 katına çıkar. Elle verilen çarpan ayrıca uygulanır, kapalı yollar kapalı kalır. Senaryo değiştiğinde bu ayar korunur. Tekrar oynatma trafik değişimlerini uygular. **Sıfırla** dinamik trafiği kapatır.

**Sonuç → Algoritma ölçümleri** penceresindeki Harita satırları, çalıştırılan kapsama ve istasyon önerisi hesaplarının sayısını ve birikimli sürelerini gösterir. Harita çizimi bu sürelere dahil edilmez. Önbellekten kullanılan kapsama sonuçları yeni hesap sayılmaz. Planlama süreleri motor toplamından ayrı tutulur.

## Simülasyonu kullanma

- **Performans → Atama** bölümünde Rastgele veya Greedy tuzağı seçilebilir. 1.000 çağrıdaki fark ve tüm boyutlardaki en yüksek fark ayrı gösterilir.
- **Algoritma ölçümleri** penceresinde Girdi, adım dışı çağrı ve yol işlemlerini gösterir. Adım, sanal dakikayı ilerleten motor işlemlerini gösterir.
- Bekleyen kuyruk 50.000 çağrı ile sınırlıdır. Örnek düğmesi kalan kapasiteye göre bir, iki veya üç çağrı ekler. Tekrar oynatmada kaydedilen sayı kullanılır.
- Yoğun operasyonlarda bekleyen çağrılar 100 kayıtlık sayfalara ayrılır. Arama bütün sayfalarda çalışır. Seçilen çağrı atandığında ve tamamlandığında ilgili sekmeye geçilir.
- **Yalnız kritik** işaretlendiğinde bekleyen, aktif ve geçmiş listelerinde yalnızca önceliği 5 olan çağrılar görünür. Haritada da aynı filtre uygulanır. Filtre açıkken kutu kırmızıyla vurgulanır. Yanındaki sayı üç listede gizlenen çağrıların toplamını gösterir. Filtre atama sırasını veya simülasyonu değiştirmez.
- **Kritik bekleyen** sayacı yalnızca henüz ekip atanmamış, önceliği 5 olan çağrıları sayar. Kritik bir çağrıya ekip atandığında sayaç düşer. Çağrı, Aktif listesinde görünmeye devam eder.
- 100'den fazla çağrı bekliyorsa hesaplama arka planda yapılır. Hesaplama sırasında yeni çağrı girişi duraklar. Haritada seçilen yol değişiklikleri adım bittiğinde uygulanır. Haritayı sürükleyebilir ve yakınlaştırabilirsiniz.
- **Geçmiş** tamamlanan çağrıları listeler. Numara araması kaydın bulunduğu sekmeyi açar. Kritik filtresi kaydı gizliyorsa kaldırılır.
- **Katmanlar → Graf görünümü** açıkken kavşağın üzerine gelerek yönleri ve geçiş sürelerini inceleyin. **Seçili ekibi takip et** ekibi görünür tutar. Elle sürüklemek takibi kapatır.
- **Kaynak Atama → Kesin** en fazla sekiz bekleyen çağrıda ekip çakışmalarını seçim sırasında çözer. Daha büyük kuyrukta Knapsack DP kullanır.
- **Sıralama · Merge / Heap** deneyinde altı girdi dağılımı seçilebilir.
- **Sonuç → Algoritma ölçümleri** adım toplamını, hazırlığı, yardımcı Merge sıralamasını ve eşleştirmeyi gösterir. Ana sıralama, ekip seçimi, toplu Dijkstra, aday, görev ve yeniden rota hesaplarını kullanılan yönteme göre ayırır. Yöntem değişikliği geçmiş ölçümleri değiştirmez. Önbellekten gelen yanıtlar yeni tarama sayılmaz.
- **Karar adımları** sekiz veya daha az bekleyen çağrıyla başlayan turlarda, ekip uygunluğunu dikkate alan en iyi seçimle karşılaştırma yapar. Önce kritik çağrı sayısı, ardından puan değerlendirilir.
- Haritadan çağrı açmadan önce türü, önceliği ve gereken ekip sayısını seçin.
- **+1 Dk** ile atama yapıldıktan sonra **Karar adımları** son turdaki sıralamayı, ilk seçimi ve ekip eşleştirmesini gösterir. Açıldığında simülasyon duraklar.
- **Katmanlar → Graf görünümü** kavşakları ve yol bağlantılarını gösterir. **Yalnız seçili ekip rotası** için hareket eden bir ekip seçin.
- Senaryo seçimi saati, çağrıları ve ekipleri sıfırlar. **Yolları aç ve sürdür** mevcut operasyonu koruyarak yol kısıtlarını kaldırır. Kalıcı bağlantı sorunu olan çağrılar beklemede kalır. Bekleyen satırın üzerine gelince gerekçeyi görebilirsiniz.
- **Katmanlar → A* ve Dijkstra rotalarını karşılaştır** seçili hareketli ekibin güzergâhını iki yöntemle hesaplar. Mavi çizgi Dijkstra’yı, turuncu kesikli çizgi A*’ı gösterir. Sol altta yol süresi ve taranan kavşak sayısı yer alır.
- Haritanın **Katmanlar** menüsünde **Rota taramasını canlandır** seçeneği C motorunun ziyaret sırasını oynatır. Bir ekip seçilmezse son atanan hareketli ekip gösterilir.
- **Sonuç** sekmesi tamamlanma oranı, bekleme ve varış sürelerini gösterir. Tüm ekipler dönüp kuyruk boşaldığında simülasyon durur. Ulaşılamayan çağrı varsa yolun açılmasını bekler.
- **Tekrar oynat** mevcut akışın çağrılarını, afetlerini ve yol değişikliklerini aynı sanal dakikalarda seçili algoritmalarla yeniden uygular. Kaydın son dakikasında durur. Tekrar sırasında yeni olay eklemek sonraki kayıtların yerini alır. Sıfırla kaydı temizler.
- **Analiz → Grafiği kaydet** gösterilen grafiği PNG olarak kaydeder.
