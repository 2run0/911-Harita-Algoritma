# Çağrı seçimi ve ekip eşleştirmesi

Her sanal dakikada önce görevler ilerler. Bekleyen çağrının puanı varsayılan olarak 100 × öncelik + beklenen dakikadır. Sağlık, itfaiye ve polis ayrı değerlendirilir. Her ekip aynı anda bir görev alır ve merkeze dönünce yeniden müsait olur.

## Uygunluk

Ankara Merkez grafında tek yönlü yollar yalnız kayıtlı yönde kullanılabilir. Yön bilgisi bulunmayan eski Yenimahalle verisi çift yönlü kabul edilir. Yol süreleri yukarı yuvarlanır ve en az bir dakikadır. Atama için merkezin ve olay yerinin aynı güçlü bağlı bileşende olması gerekir. Her merkezden açık yollarda ileri ve ters yönde erişilen kavşakların kesişimi alınır. Aynı bileşendeki merkezler sonucu paylaşır. Yol değişince kayıt yenilenir. Gidiş veya dönüş yoksa çağrı bekler. Trafik değiştiğinde araç, girdiği yolun yalnızca kalan kısmını kat eder. Yeni rota sonraki kavşaktan hesaplanır. Açık rota kalmadığında araç bulunduğu noktada bekler. Yol açıldığında aynı konumdan devam eder. Bu kural dönüş yoluna da uygulanır.

Kritik çağrılar (öncelik 5) açık rota varsa ilk dakikadan itibaren süre sınırından muaftır. Diğer çağrılarda normal akışta ilk 15 dakika için yol sınırı 30 dk, kriz karşılaştırmasında 12 dk'dır. Bekleme 15 dakikaya ulaşınca ulaşılabilir tüm ekipler aday olur. Bu eşik arayüzdeki gecikme işaretine dayanır ve bir simülasyon tercihidir. Yol bağlantısı veya ekip yoksa bekleme devam edebilir.

## Haritadan yol seçimi

**Yolu Kapat** ve **Yoğun Trafik** modlarında imlece en yakın görünür yol parçası vurgulanır. Tıklama en fazla 8 piksel uzaktaki tek parçayı etkiler. Çift yönlü yolun iki yönü birlikte değişir. Yoğun trafik kapalı yolu açmaz. Hesaplama sürüyorsa işlem adım sonunda uygulanır.

Senaryo değiştiğinde kapalı yollar korunur. Afet senaryosu çağrıları, afet bölgesini ve yoğun trafiği yükler. **Yolları Aç** kısıtları kaldırır. **Sıfırla** yeni bir operasyon başlatır. Bağımsız A/B analizinde iki yöntem de aynı hazır afet kapanmalarıyla çalışır.

## Kavşak numarasıyla koridor seçimi

Simülasyon motorunda kavşak numarasıyla da koridor seçilebilir. Kavşağın cadde adı, grafın yönlü bağlantılarındaki adlarla karşılaştırılır. Önce çıkışlar, ardından tek yönlü bir yolun sonundaki girişler değerlendirilir. Aynı adlı en fazla dört parça seçilir. Her parçanın gerçek yönü korunur. Karşı yöndeki bağlantı ancak aynı caddeye aitse değişir. Paralel kenarlarda en düşük maliyetli kayıt ve onun adı kullanılır.

Kavşağın adı yoksa tek bir belirgin cadde varsa o seçilir. Birden çok olası cadde varsa seçim yapılmaz. Tüm bağlantılar isimsizse yalnız ilk uygun parça değiştirilir. Seçim istasyon düğümüne doğru ilerlemez. Uygun parça bulunamazsa kullanıcı bilgilendirilir ve tekrar oynatma kaydı değişmez. Operasyon kaydındaki sayı fiziksel parçaları ifade eder. İki yönü değişen bir parça bir kez sayılır.

861 numaralı kavşakta işlem 15 Temmuz Milli İrade Meydanı üzerinde 861 → 839 → 1875 → 669 yolunu izler. 861 → 23257 bağlantısı Gazi Mustafa Kemal Bulvarı'na aittir ve açık kalır. [Arayüz testi](../tests/test_control_panel.py) bu örnekte kapatma, yoğunluk, tekrar oynatma ve eski maliyete dönüşü kontrol eder.

[Harita testi](../tests/test_corridors.py) Ankara verisinde 42.325 kavşağı tarar. 29.597 kavşakta adlandırılmış bağlantılar, 12.724 kavşakta isimsiz tek parça seçilir. 3565, 4046, 11558 ve 25388 numaralı kavşaklarda eşleşen parçanın diğer ucunda istasyon olduğu için işlem uygulanmaz. Yol adları doğrudan kaynak haritadaki bağlantılardan doğrulanır. Kapatma ve yoğunluk aynı parçaları etkilemeli, yollar açıldığında eski maliyetler geri gelmelidir.

## Seçim

Her çağrı aynı türden 1–3 ekip ister. Elle açılan çağrıda kullanıcı sayıyı seçer. Afet denemelerinde kritik yangınlara üç ekip, kalan yüksek öncelikli çağrıların çift sıra numaralı olanlarına iki ekip, diğerlerine bir ekip ayrılır. Sıra sıfırdan başlar. Bu dağılım simülasyona özgü bir varsayımdır. Örnek çağrı düğmesinde önceliği en az 4 olan çağrılar mümkünse iki ekip ister.

Kapasite o anda müsait ekip sayısıdır. Gerekli sayıda uygun araç bulunmayan çağrı bekler. Kritik çağrıların seçimde önce gelmesi için B değeri, uygun çağrı puanları toplamının bir fazlası olarak hesaplanır. Bu ek değer kaydedilen puanlara dahil edilmez.

- Knapsack DP, kritik çağrı başına B ekleyerek önce kritik çağrı sayısını, ardından toplam puanı en yükseğe çıkarır. Bu garanti yalnızca kapasiteye göre yapılan ilk seçim içindir.
- Greedy, puanı ekip ihtiyacına böler. Kritik çağrılara bölmeden önce B × ekip ihtiyacı eklenir.

Örneğin üç ekip varsa 301 puanlı iki ekip isteyen çağrı ile 401 puanlı üç ekip isteyen çağrı birlikte karşılanamaz. Greedy ilkini, Knapsack ikincisini seçer.

## Eşleştirme ve müdahale

Greedy ve Knapsack ile seçilen çağrılar öncelik bonusu eklenmiş puana göre işlenir. Ekipler yol süresi, eşitlikte ekip kimliği ile sıralanır. Boş ekip yoksa daha önce eşleşen çağrıyı başka uygun ekibe taşımaya izin veren bir artırma yolu aranır. Gereken ekip sayısına ulaşılamazsa o çağrı için yapılan tüm eşleştirme değişiklikleri geri alınır. Yer kalırsa yedek adaylara geçilir. Bu işlem toplam yol süresini veya gelecek dakikaların sonuçlarını eniyilemez.

İlk gelen ekipler olay yerinde diğerlerini bekler. Varış süresi son ekibin gelişine göre ölçülür. Müdahale aynı anda başlar. Her çağrı bir kez puanlanır ve bir kez tamamlanır. Araçlar kendi merkezlerine ayrı ayrı döner.

Ayrı C deneyinde kapasite toplam süreyi gösterir. Gerçek haritadaki karşılaştırmanın sonuçları [kriz tablosundadır](../benchmarks/results/crisis_results.csv).

## Kesin seçim

Her adım başında bekleyen çağrı sayısı sekizi aşıyorsa Knapsack çalışır. Sayı sekize düştüğünde kesin seçim yeniden devreye girer. Ekip havuzları hizmet türüne göre ayrıdır. Her türde öncelikle karşılanan kritik çağrı sayısı, eşitlikte toplam puan en yüksek olacak şekilde seçim yapılır. Amaç o dakikadaki atamadır.

Her alt kümenin erişebildiği farklı ekip sayısı toplam talebini karşılamalıdır. Bir çağrının tüm ekip yerleri aynı adaylara sahip olduğundan tam çağrılarla yapılan Hall denetimi yeterlidir. Bir küme ancak kendi sınırı ve birer çağrı çıkarılmış tüm alt kümeler geçerliyse kabul edilir. n çağrı ve k ekip için süre O(2ⁿ n(k+1)), alan O(2ⁿ + nk + n) olur. Seçilen çağrılara artırma yollarıyla ekip atanır.

Örnek olarak üç ekipten yalnız ikisi sahaya ulaşabilsin. 401 puanlı çağrı bu iki ekibi birlikte, 301 puanlı iki çağrı ise her biri farklı bir ekibi istesin. Kapasiteyi üç alan Knapsack ilk çağrı ile tekli çağrılardan birini seçer. Eşleştirmede 401 puan gerçekleşir. Kesin seçim iki tekli çağrıya 602 puan kazandırır. Bu örnek [otomatik testte](../tests/test_dispatch_metrics.py) denetlenir.
