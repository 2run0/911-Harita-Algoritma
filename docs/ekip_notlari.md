# Geçmiş dalın entegrasyon notları

Bu notlar birleşme öncesindeki dalı anlatır. Güncel sürümde dört algoritma çifti entegredir. [Güncel yöntem ve sonuçlar](analiz.md).

## Üye 1 için öneri

Bu `feat/c-sorting-ui` çalışma ağacında `c_core/pathfinding.c` ve canlı rota/ziyaret edilen düğüm entegrasyonu bulunmuyor. Dijkstra ve A* implementasyonları kendi dalında tamamlanınca ortak `engine.h` sözleşmesine göre birleştirilmeli; harita üzerinde rota doğruluğu ve 100–50.000 düğüm performansı raporlanmalı.

## Üye 2 için öneri

Bu çalışma ağacında `c_core/dispatch.c` ve `python_app/simulation.py` bulunmuyor. Greedy kaynak atama ile 0/1 Knapsack DP aynı ihbar/araç girdilerinde karşılaştırılmalı; kaynak kullanımı, toplam öncelik/kazanç ve küçük örneklerde optimal çözüme uzaklık raporlanmalı.

## Teslim öncesi ortak kontrol

Şu an yerel depoda yalnızca `main` ve `feat/c-sorting-ui` dalları var. Üye 1 ve Üye 2 kodları bu dala entegre edilmeden bütün proje için PDF'deki algoritma ve çalışan uygulama koşullarının karşılandığı söylenemez. Son birleştirmede `engine.h` imzaları, rota/kaynak-atama ekranı, bütünleşik testler ve birleşik rapor doğrulanmalı.
