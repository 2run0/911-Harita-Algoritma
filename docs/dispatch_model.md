# Çağrı seçimi ve ekip eşleştirmesi

Her sanal dakikada önce görevler ilerler. Bekleyen çağrının puanı varsayılan olarak 100 × öncelik + beklenen dakikadır. Sağlık, itfaiye ve polis ayrı değerlendirilir. Her ekip aynı anda bir görev alır ve merkeze dönünce yeniden müsait olur.

## Uygunluk

Ankara Merkez grafında tek yönlü yollar yalnız kayıtlı yönde kullanılabilir. Yön bilgisi bulunmayan eski Yenimahalle verisi çift yönlü kabul edilir. Yol süreleri yukarı yuvarlanır ve en az bir dakikadır. Atama için merkezin ve olay yerinin aynı güçlü bağlı bileşende olması gerekir. Her merkezden açık yollarda ileri ve ters yönde erişilen kavşakların kesişimi alınır. Aynı bileşendeki merkezler sonucu paylaşır. Yol değişince kayıt yenilenir. Gidiş veya dönüş yoksa çağrı bekler. Trafik değiştiğinde araç, girdiği yolun yalnızca kalan kısmını kat eder. Yeni rota sonraki kavşaktan hesaplanır. Açık rota kalmadığında araç bulunduğu noktada bekler. Yol açıldığında aynı konumdan devam eder. Bu kural dönüş yoluna da uygulanır.

Kritik çağrılar (öncelik 5) açık rota varsa ilk dakikadan itibaren süre sınırından muaftır. Diğer çağrılarda normal akışta ilk 15 dakika için yol sınırı 30 dk, kriz karşılaştırmasında 12 dk'dır. Bekleme 15 dakikaya ulaşınca ulaşılabilir tüm ekipler aday olur. Bu eşik arayüzdeki gecikme işaretine dayanır ve bir simülasyon tercihidir. Yol bağlantısı veya ekip yoksa bekleme devam edebilir.

## Seçim

Her çağrı aynı türden 1–3 ekip ister. Elle açılan çağrıda kullanıcı sayıyı seçer. Afet denemelerinde kritik yangınlara üç ekip, kalan yüksek öncelikli çağrıların çift sıra numaralı olanlarına iki ekip, diğerlerine bir ekip ayrılır. Sıra sıfırdan başlar. Bu dağılım simülasyona özgü bir varsayımdır. Örnek çağrı düğmesinde önceliği en az 4 olan çağrılar mümkünse iki ekip ister.

Kapasite o anda müsait ekip sayısıdır. Gerekli sayıda uygun araç bulunmayan çağrı bekler. Kritik çağrıların seçimde önce gelmesi için B değeri, uygun çağrı puanları toplamının bir fazlası olarak hesaplanır. Bu ek değer kaydedilen puanlara dahil edilmez.

- Knapsack DP, kritik çağrı başına B ekleyerek önce kritik çağrı sayısını, ardından toplam puanı en yükseğe çıkarır. Bu garanti yalnızca kapasiteye göre yapılan ilk seçim içindir.
- Greedy, puanı ekip ihtiyacına böler. Kritik çağrılara bölmeden önce B × ekip ihtiyacı eklenir.

Örneğin üç ekip varsa 301 puanlı iki ekip isteyen çağrı ile 401 puanlı üç ekip isteyen çağrı birlikte karşılanamaz. Greedy ilkini, Knapsack ikincisini seçer.

## Eşleştirme ve müdahale

Seçilen çağrılar öncelik bonusu eklenmiş puana göre işlenir. Ekipler yol süresi, eşitlikte ekip kimliği ile sıralanır. Boş ekip yoksa daha önce eşleşen çağrıyı başka uygun ekibe taşımaya izin veren bir artırma yolu aranır. Gereken ekip sayısına ulaşılamazsa o çağrı için yapılan tüm eşleştirme değişiklikleri geri alınır. Yer kalırsa yedek adaylara geçilir. Bu işlem toplam yol süresini veya gelecek dakikaların sonuçlarını eniyilemez.

İlk gelen ekipler olay yerinde diğerlerini bekler. Varış süresi son ekibin gelişine göre ölçülür. Müdahale aynı anda başlar. Her çağrı bir kez puanlanır ve bir kez tamamlanır. Araçlar kendi merkezlerine ayrı ayrı döner.

Ayrı C deneyinde kapasite toplam süreyi gösterir. Gerçek haritadaki karşılaştırmanın sonuçları [kriz tablosundadır](../benchmarks/results/crisis_results.csv).
