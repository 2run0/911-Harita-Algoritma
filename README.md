# BMT317 - Sıralama Algoritmalarının Performans Karşılaştırması

Bu proje, Gazi Üniversitesi Teknoloji Fakültesi Bilgisayar Mühendisliği Bölümü BMT317 Algoritmalar dersi kapsamında geliştirilmiştir. Farklı sıralama algoritmalarının zaman karmaşıklıkları, karşılaştırma sayıları, veri hareketleri ve bellek kullanımları deneysel olarak incelenmiştir.

---

## 1. Proje Yapısı

```text
├── sorting_algorithms.py  # 7 farklı sıralama algoritması, Metrics sınıfı ve is_sorted kontrolü
├── benchmark.py           # Veri üretim, 5 tekrarlı deney döngüsü ve results.csv üreticisi
├── plotter.py             # CSV verilerinden grafik üreten görselleştirme scripti
├── results.csv            # Ham deney sonuçları tablosu
├── figures/               # Üretilen yüksek çözünürlüklü grafikler (PNG)
├── README.md              # Çalıştırma ve kurulum dokümantasyonu
└── BMT317_Proje_Raporu.pdf# Ayrıntılı akademik analiz raporu