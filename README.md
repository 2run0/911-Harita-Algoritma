# BMT-317: 112 Acil Durum Çağrı, Kaynak Atama ve Dinamik Rota Optimizasyon Simülatörü

Ankara Merkez yol ağı üzerinde çalışan; performans kritik algoritmaların **C**, görselleştirme ve simülasyon arayüzünün **Python (PyQt6)** ile geliştirildiği acil durum yönetim simülatörü.

## Hedeflenen sistem mimarisi

- **C çekirdeği (`c_core/`):** Algoritmalar harici kütüphane kullanmadan C ile uygulanır ve paylaşımlı motor kitaplığı olarak derlenir.
- **Python katmanı (`python_app/`):** PyQt6 masaüstü arayüzü, harita ve simülasyon akışı; `ctypes` ile C motoru bağlantısı ve `matplotlib` benchmark grafikleri.
- **Veri (`data/`):** Ankara Merkez yol ağı; 42.325 kavşak, 75.324 yol parçası ve park/alan geometrileri.

## 3 kişilik iş bölümü

Her ekip üyesi kendi algoritma çiftinin **C implementasyonundan, Big-O analizinden, benchmark testlerinden ve rapor bölümünden** sorumludur.

| Üye | Algoritma sorumluluğu (C + benchmark + rapor) | Python / entegrasyon payı | Dal |
| --- | --- | --- | --- |
| **Üye 1: Rota ve Graf** | `c_core/pathfinding.c` — CSR graf, sıfırdan Min-Heap, **Dijkstra vs. A*** (Haversine); 100–50.000 düğüm testleri. | Harita üzerinde canlı rota ve taranan düğüm görselleştirmesi (`map_viewer.py`). | `feat/c-pathfinding` |
| **Üye 2: Kaynak Atama** | `c_core/dispatch.c` — **Greedy vs. 0/1 Knapsack DP**; 20–1.000 eşzamanlı ihbar ve optimal çözüme uzaklık analizi. | Tick tabanlı sanal saat, araç meşgullük döngüsü ve ihbar kuyruğu (`simulation.py`). | `feat/c-dispatch` |
| **Üye 3: Önceliklendirme** | `c_core/sorting.c` — **Merge Sort vs. Heap Sort**; 100–50.000 ihbar süre/bellek benchmark'ı ve grafik üretimi. | `c_bridge.py` (`ctypes` köprüsü), PyQt6 kontrol/kıyaslama paneli ve motor derleme betiği. | `feat/c-sorting-ui` |

> **Ortak sözleşme:** `c_core/engine.h` dosyasındaki fonksiyon imzaları ekipçe kullanılır; her üye kendi C dosyasını bu imzalara göre geliştirir.

## Kurulum ve çalıştırma

Python 3.10 veya üstü gerekir. Tam komuta merkezi için PyQt6, matplotlib ve GCC uyumlu bir C derleyicisi gerekir. Windows'ta MinGW-w64 GCC'yi PATH'e ekleyin.

```bash
# Python bağımlılıkları
python -m pip install PyQt6 matplotlib

# Varsayılan uygulama: yüksek ayrıntılı Merkez Ankara haritası
python python_app/map_viewer.py

# Tam komuta merkezi ve C algoritmaları
python python_app/build_engine.py
python python_app/control_panel.py
```

Windows'ta `baslat.bat` veya `baslat_komuta_merkezi.bat`, büyük Ankara haritasını ve algoritma panelini aynı pencerede açar. Yalnız haritayı çalıştırmak için `python python_app/map_viewer.py` kullanılır. Harita verisi `data/ankara_merkez.json.gz` dosyasından yüklenir.

## Test ve benchmark

```bash
# Sıralama doğruluk testleri
python -m unittest discover -s tests -v

# Benchmark sonuçları ve grafikler
python benchmarks/sort_benchmark.py
```

Benchmark betiği 100, 1.000, 5.000, 10.000 ve 50.000 kayıt üzerinde iki sıralama yöntemini beşer kez karşılaştırır. Sonuçlar `benchmarks/out/` dizinine yazılır. Bellek ölçümü Python köprüsü için `tracemalloc`, C algoritmasının ek alanı için teorik yardımcı bellek hesabı kullanır.
