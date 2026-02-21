# LinkedIn Hesap Yönetim Sistemi — Claude Code Kılavuzu

## Proje Özeti

Bu proje, OpenClaw MCP server'ı üzerinden Claude Code'un LinkedIn hesabını tam otomatik ama **insan onaylı (human-in-the-loop)** bir mimariyle yönetmesini sağlar. Playwright tabanlı browser automation, SQLite veri katmanı ve FastAPI onay arayüzü üzerine kuruludur.

---

## Temel Mimari

```
Claude Code (Orkestratör)
    │
    ├── OpenClaw MCP Server (Browser Automation)
    │       └── Playwright → LinkedIn (Chromium)
    │
    ├── SQLite (Veri & Audit Katmanı)
    │       ├── actions_queue (bekleyen işlemler)
    │       ├── completed_actions (tamamlananlar)
    │       ├── contacts (bağlantılar)
    │       └── jobs (iş ilanları)
    │
    └── FastAPI (Human-in-the-Loop Onay Arayüzü)
            └── http://localhost:8000
```

---

## Klasör Yapısı

```
linkedin-manager/
├── CLAUDE.md                    # Bu dosya
├── .env                         # Gizli değişkenler (git'e ekleme!)
├── .gitignore
├── requirements.txt
│
├── data/
│   ├── user_profile.json        # Kullanıcı CV & tercihler (Claude Code bunu okur)
│   ├── linkedin.db              # SQLite veritabanı
│   └── session.json             # LinkedIn oturum cookie'leri
│
├── core/
│   ├── __init__.py
│   ├── browser.py               # OpenClaw/Playwright bağlantısı
│   ├── database.py              # SQLite işlemleri
│   ├── rate_limiter.py          # Rate limiting
│   └── human_loop.py            # Onay mekanizması
│
├── linkedin/
│   ├── __init__.py
│   ├── auth.py                  # Giriş & session yönetimi
│   ├── profile.py               # Profil okuma/güncelleme
│   ├── connections.py           # Bağlantı istekleri
│   ├── messaging.py             # Mesajlaşma
│   ├── jobs.py                  # İş arama, eşleştirme & başvuru (ANA MODÜL)
│   ├── feed.py                  # Feed etkileşimleri (like, yorum)
│   └── search.py                # Kişi & şirket arama
│
├── api/
│   ├── __init__.py
│   └── approval_server.py       # FastAPI onay sunucusu
│
├── skills/                      # Claude Code skill dosyaları
│   ├── connect.md
│   ├── message.md
│   ├── apply_job.md             # Detaylı iş arama & başvuru akışı
│   └── update_profile.md
│
└── tests/
    └── test_*.py
```

---

## Kurulum

### 1. Gereksinimler

```bash
pip install playwright fastapi uvicorn sqlite-utils python-dotenv anthropic openai httpx
playwright install chromium
```

### 2. .env Dosyası

```env
LINKEDIN_EMAIL=your@email.com
LINKEDIN_PASSWORD=your_password
ANTHROPIC_API_KEY=sk-ant-...
OPENCLAW_HOST=localhost
OPENCLAW_PORT=9222
APPROVAL_SERVER_PORT=8000
DB_PATH=./data/linkedin.db
SESSION_PATH=./data/session.json
```

### 3. OpenClaw Başlatma

```bash
# OpenClaw MCP server'ı başlat (ayrı terminal)
openclaw serve --port 9222 --browser chromium --headless false
```

---

## Claude Code Kullanım Talimatları

### Genel Çalışma Prensibi

Claude Code bu projede şu rolü üstlenir:
- Kullanıcıdan isteği al
- İlgili LinkedIn modülünü çağır
- **Her kritik işlem için önce kullanıcıdan onay al**
- İşlemi gerçekleştir
- Audit log'a kaydet

### Kritik Kural: İnsan Onayı Gereken İşlemler

Aşağıdaki işlemleri **ASLA otomatik yapma**, önce kullanıcıya göster ve onay bekle:

```
✅ Onay Gerektiren İşlemler:
- Bağlantı isteği göndermek
- Mesaj göndermek
- İş başvurusu yapmak
- Profil bilgisi güncellemek
- Post/yorum paylaşmak
- Bağlantı kaldırmak

⚡ Otomatik Yapılabilir (onay gerekmez):
- Profil bilgisi okumak
- İş ilanı aramak
- Kişi aramak
- Feed görüntülemek
- Bağlantı listesi almak
```

### Onay Akışı

```python
# Her kritik işlemden önce şu pattern'i kullan:
action = {
    "type": "connection_request",
    "target": "Ali Veli",
    "profile_url": "https://linkedin.com/in/aliveli",
    "message": "Merhaba Ali Bey, bağlantı kurmak istiyorum.",
    "reason": "Yazılım sektöründe ortak bağlantılarımız var"
}
# Kullanıcıya göster → onay al → sonra gerçekleştir
```

---

## Skill Dosyaları

Her skill, Claude Code'un belirli bir LinkedIn görevini nasıl yapacağını tanımlar.

### skills/connect.md — Bağlantı İsteği

```markdown
## Bağlantı İsteği Gönderme

**Amaç:** LinkedIn'de hedef kişiye bağlantı isteği gönder.

**Adımlar:**
1. `linkedin/search.py::search_person(name, filters)` ile kişiyi bul
2. Profil sayfasını `linkedin/profile.py::get_profile(url)` ile oku
3. Ortak bağlantıları ve şirketi kontrol et
4. Kişiselleştirilmiş not taslağı oluştur (max 300 karakter)
5. **KULLANICIYA GÖSTER VE ONAY BEKLE**
6. Onay sonrası `linkedin/connections.py::send_request(url, note)` çağır
7. `core/database.py::log_action()` ile kaydet

**Rate Limit:** Günde max 20 bağlantı isteği

**Hata Durumları:**
- "Already connected" → atla, log'a yaz
- "Pending request" → atla
- Rate limit aşımı → dur ve kullanıcıya bildir
```

### skills/message.md — Mesaj Gönderme

```markdown
## Mesaj Gönderme

**Amaç:** Mevcut bağlantılara LinkedIn mesajı gönder.

**Adımlar:**
1. Kişinin bağlantı listesinde olduğunu doğrula
2. Önceki mesajlaşma geçmişini kontrol et (`linkedin/messaging.py::get_thread`)
3. Kullanıcının talimatlarına göre mesaj taslağı oluştur
4. **TASLAĞU KULLANICIYA GÖSTER VE ONAY BEKLE**
5. Onay sonrası `linkedin/messaging.py::send_message(profile_url, text)` çağır
6. Log'a kaydet

**Rate Limit:** Saatte max 10 mesaj, günde max 50

**Spam Koruması:**
- Aynı kişiye 7 gün içinde birden fazla mesaj gönderme
- Şablon mesaj kullanma (her mesaj kişiselleştirilmiş olmalı)
```

### skills/apply_job.md — İş Arama & Başvuru (Detaylı)

```markdown
## İş Arama & Başvuru Sistemi

**Amaç:** LinkedIn'de uygun iş ilanlarını bul, filtrele, eşleştir ve başvuru yap.

---

### AŞAMA 1: Kullanıcı Profilini Yükle

Başlamadan önce `data/user_profile.json` dosyasını oku. Bu dosya yoksa kullanıcıdan şunları iste:
- Mevcut unvan ve yıl bazında deneyim
- Teknik beceriler (programlama dilleri, araçlar, frameworkler)
- Sektör tercihleri
- Lokasyon tercihleri (uzaktan, hibrit, ofis / şehir)
- Maaş beklentisi (opsiyonel, sadece filtreleme için)
- Kırmızı çizgiler (kesinlikle başvurulmayacak şirket/sektörler)

---

### AŞAMA 2: İş Arama

`linkedin/jobs.py::search_jobs()` fonksiyonunu şu parametrelerle çağır:

```python
search_params = {
    "keywords": ["python developer", "backend engineer"],  # birden fazla arama yap
    "location": "İstanbul",                                # veya "Remote"
    "date_posted": "past_week",                            # past_24h | past_week | past_month
    "experience_level": ["mid_senior", "senior"],          # internship | entry | associate | mid_senior | senior | director
    "job_type": ["full_time", "contract"],                 # full_time | part_time | contract | temporary | internship
    "remote": "hybrid",                                    # on_site | remote | hybrid
    "easy_apply_only": False,                              # True = sadece Easy Apply ilanları
    "salary_min": 50000,                                   # opsiyonel
}
```

**Arama Stratejisi:**
- Farklı keyword kombinasyonları ile 3-5 ayrı arama yap
- Sonuçları birleştir ve tekrarları kaldır
- Maksimum 100 ilan topla (rate limit için)

---

### AŞAMA 3: İlan Detaylarını Çek

Her ilan için `linkedin/jobs.py::get_job_detail(job_id)` ile şunları çek:
- Tam iş tanımı (job description)
- Gerekli beceriler (required skills)
- Tercih edilen beceriler (preferred skills)
- Şirket bilgisi ve çalışan sayısı
- Başvuru türü: Easy Apply mi, External mi?
- Başvuruya kaç kişi başvurdu (rekabet analizi)
- İlanın yayınlanma tarihi

---

### AŞAMA 4: Uygunluk Skoru Hesapla

Her ilan için Claude şu kriterleri değerlendirerek 0-100 arası skor üretir:

```python
scoring_criteria = {
    "skill_match": 40,        # Gerekli becerilerden kaç tanesi uyuşuyor
    "experience_match": 25,   # Deneyim yılı uyumu
    "location_match": 15,     # Lokasyon tercihi uyumu
    "title_match": 10,        # Unvan benzerliği
    "company_size_fit": 5,    # Şirket büyüklüğü tercihi
    "recency_bonus": 5,       # Son 3 günde yayınlandıysa bonus
}
```

**Skor Yorumu:**
- 85-100: Mükemmel eşleşme → Öncelikli başvur
- 70-84: İyi eşleşme → Başvur
- 55-69: Orta eşleşme → Kullanıcıya sor
- 0-54: Zayıf eşleşme → Atla (kullanıcı istemediği sürece)

---

### AŞAMA 5: Başvuru Listesini Kullanıcıya Sun

**ASLA otomatik başvurma.** Şu formatta göster:

```
📋 BAŞVURU ÖNERİLERİ — 2024-02-21
════════════════════════════════════════════

✅ YÜKSEK ÖNCELIK (Skor 85+)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. [92] Senior Python Developer — TechCorp A.Ş.
   📍 İstanbul (Hibrit) | 💰 80-120k TL | 👥 500-1000 çalışan
   🏷️  Python, FastAPI, PostgreSQL, Docker ✓ (8/10 beceri uyuşuyor)
   ⚡ Easy Apply | 📅 2 gün önce | 👤 47 başvuru
   🔗 linkedin.com/jobs/view/123456

2. [88] Backend Engineer — StartupXYZ
   📍 Remote | 💰 Belirtilmemiş | 👥 50-200 çalışan
   🏷️  Python, Django, AWS ✓ (7/10 beceri uyuşuyor)
   🌐 External Apply | 📅 1 gün önce | 👤 23 başvuru
   🔗 linkedin.com/jobs/view/789012

📊 ORTA ÖNCELIK (Skor 55-84) — 8 ilan
❌ DÜŞÜK UYUM (Skor <55) — 12 ilan (atlandı)

════════════════════════════════════════════
Hangi ilanlara başvurmamı istersiniz?
[hepsi / 1,2,3 / hayır / detay göster 1]
```

---

### AŞAMA 6: Başvuru Türüne Göre İşlem

#### 6a. Easy Apply (LinkedIn'de Doğrudan)

`linkedin/jobs.py::easy_apply(job_id, form_data)` fonksiyonu:

1. Easy Apply formunu aç
2. **Formdaki soruları tespit et:**

```python
form_fields = {
    "phone": user_profile.phone,                    # otomatik doldur
    "email": user_profile.email,                    # otomatik doldur
    "years_of_experience": user_profile.years_exp,  # otomatik doldur
    "cover_letter": None,                           # Claude oluşturur → kullanıcı onaylar
    "salary_expectation": None,                     # ASLA tahmin etme, kullanıcıya sor
    "start_date": user_profile.availability,        # otomatik doldur
    "work_authorization": None,                     # kullanıcıya sor
    "custom_questions": []                          # tespit edip kullanıcıya göster
}
```

3. **Özel sorular varsa (custom questions):**
   - Soruları listele
   - Kullanıcıdan cevap bekle
   - Onaylanan cevapları forma gir

4. **Kapak mektubu gerekiyorsa:**
   - İş tanımını ve kullanıcı profilini analiz et
   - Kişiselleştirilmiş taslak oluştur (max 300 kelime)
   - **Kullanıcıya göster, onay/düzenleme bekle**
   - Onaylanan versiyonu forma gir

5. Son önizlemeyi kullanıcıya göster → "Gönder" onayı al → Gönder

#### 6b. External Apply (Dış Bağlantı)

```python
external_job_info = {
    "company": "TechCorp",
    "title": "Senior Developer",
    "apply_url": "https://techcorp.com/careers/123",
    "deadline": "2024-03-01",
    "notes": "CV + GitHub linki istiyor"
}
```

- URL'yi kullanıcıya ver
- Başvuru adımlarını özetle (varsa)
- `jobs` tablosunda `applied=0, external_url=X` olarak kaydet
- Kullanıcı başvurunca `applied=1` olarak güncelle

---

### AŞAMA 7: Kayıt & Takip

Her başvuru sonrası DB'ye kaydet:

```sql
INSERT INTO jobs (
    linkedin_job_id, title, company, location, url,
    description, apply_type, applied, applied_at,
    match_score, cover_letter, form_answers, status
) VALUES (...);
```

`status` değerleri: `applied` | `rejected` | `interview` | `offer` | `withdrawn`

---

### Gelişmiş Özellikler

#### İlan Takibi (Job Tracker)
- Başvurulan ilanları takip et
- Şirketin cevap vermediği ilanları tespit et (14 gün)
- Takip mesajı göndermeyi öner

#### Uyarı Sistemi (Job Alerts)
- Belirli anahtar kelimeler için yeni ilan uyarısı kur
- `linkedin/jobs.py::set_job_alert(keywords, frequency)` ile yapılandır
- Günlük/haftalık özet raporu oluştur

#### Şirket Araştırması
Başvuru öncesi `linkedin/jobs.py::research_company(company_url)` çağır:
- Şirket büyüklüğü ve büyüme trendi
- Son işe alımlar (hangi roller)
- Ortak bağlantılar (içeriden tavsiye imkânı?)
- Glassdoor benzeri yorum özeti (varsa)
- Son haberler / funding durumu

**Önemli:** İçeriden bağlantı varsa, başvurudan ÖNCE o kişiye mesaj atmayı öner.

---

### Rate Limit & Dikkat Edilecekler

```python
JOB_LIMITS = {
    "easy_apply_per_day": 10,         # günde max Easy Apply
    "job_search_per_session": 5,      # oturum başına max arama
    "job_detail_fetch_delay": (3, 7), # ilan detayı çekme arası bekleme
}
```

**ASLA yapma:**
- Ücret/maaş alanını tahmin ederek doldurma
- Kullanıcının CV'sinde olmayan becerileri forma yazma
- Aynı ilana iki kez başvurma (DB'yi kontrol et)
- Başvuru formunu yarım bırakma (tamamla ya da iptal et)
- Yanlış iletişim bilgisi girme
```

### skills/update_profile.md — Profil Güncelleme

```markdown
## Profil Güncelleme

**Amaç:** LinkedIn profil bilgilerini güncelle.

**Adımlar:**
1. Mevcut profili `linkedin/profile.py::get_full_profile()` ile çek
2. Kullanıcının değişiklik talebini mevcut bilgiyle karşılaştır
3. **DEĞİŞİKLİKLERİ ÖNCE/SONRA FORMATINDA KULLANICIYA GÖSTER**
4. Onay sonrası `linkedin/profile.py::update_section(section, data)` çağır
5. Değişikliği doğrula ve log'a kaydet

**Güncellenebilir Alanlar:**
- Başlık (headline)
- Hakkında (about/summary)
- Deneyim ekleme/düzenleme
- Eğitim ekleme/düzenleme
- Beceriler (skills)
- Profil fotoğrafı (dosya path'i gerekli)
```

---

## Core Modüller

### core/human_loop.py

```python
"""
Human-in-the-loop onay mekanizması.
Claude Code her kritik işlem öncesi bu modülü kullanmalı.
"""

import json
from typing import Any, Dict
from datetime import datetime

class HumanApproval:
    def __init__(self, approval_server_url: str = "http://localhost:8000"):
        self.server_url = approval_server_url
    
    def request_approval(self, action: Dict[str, Any]) -> bool:
        """
        Kullanıcıdan onay iste. 
        True: onaylandı, False: reddedildi
        """
        print("\n" + "="*60)
        print("⚠️  ONAY GEREKLİ")
        print("="*60)
        print(f"İşlem Türü: {action.get('type', 'Bilinmiyor')}")
        print(f"Hedef: {action.get('target', '-')}")
        print(f"Detay: {json.dumps(action.get('details', {}), ensure_ascii=False, indent=2)}")
        print("="*60)
        
        response = input("\nBu işlemi onaylıyor musunuz? (e/h): ").strip().lower()
        return response in ('e', 'evet', 'y', 'yes')
    
    def bulk_approval(self, actions: list) -> list:
        """Çoklu işlem için toplu onay. Onaylananları döndürür."""
        print(f"\n📋 {len(actions)} işlem için onay isteniyor:\n")
        for i, action in enumerate(actions, 1):
            print(f"{i}. {action.get('type')}: {action.get('target')}")
        
        print("\nSeçenekler:")
        print("  'hepsi' - Tümünü onayla")
        print("  '1,3,5' - Belirli numaraları onayla")  
        print("  'hayır' - Tümünü reddet")
        
        response = input("\nSeçiminiz: ").strip().lower()
        
        if response == 'hepsi':
            return actions
        elif response == 'hayır':
            return []
        else:
            indices = [int(x.strip())-1 for x in response.split(',') if x.strip().isdigit()]
            return [actions[i] for i in indices if i < len(actions)]
```

### core/rate_limiter.py

```python
"""
LinkedIn rate limiting - tespit edilmemek için kritik!
"""

import time
import random
from datetime import datetime, date
from core.database import Database

class RateLimiter:
    DAILY_LIMITS = {
        'connection_request': 20,
        'message': 50,
        'profile_view': 100,
        'search': 200,
        'job_apply': 10,
        'like': 100,
        'comment': 20,
    }
    
    DELAYS = {
        'min': 2,      # saniye
        'max': 8,      # saniye
        'after_action': (5, 15),  # kritik işlem sonrası
    }
    
    def __init__(self, db: Database):
        self.db = db
    
    def can_perform(self, action_type: str) -> tuple[bool, str]:
        """İşlem yapılabilir mi kontrol et."""
        today_count = self.db.get_daily_count(action_type)
        limit = self.DAILY_LIMITS.get(action_type, 10)
        
        if today_count >= limit:
            return False, f"Günlük {action_type} limiti aşıldı ({today_count}/{limit})"
        return True, f"OK ({today_count}/{limit})"
    
    def human_delay(self, action_type: str = None):
        """İnsan gibi rastgele bekleme süresi ekle."""
        if action_type in ('connection_request', 'message', 'job_apply'):
            delay = random.uniform(*self.DELAYS['after_action'])
        else:
            delay = random.uniform(self.DELAYS['min'], self.DELAYS['max'])
        
        print(f"⏳ {delay:.1f}s bekleniyor...")
        time.sleep(delay)
```

### core/database.py

```python
"""
SQLite veri ve audit katmanı.
"""

import sqlite3
from datetime import datetime, date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS actions_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type TEXT NOT NULL,
    target_url TEXT,
    target_name TEXT,
    payload TEXT,  -- JSON
    status TEXT DEFAULT 'pending',  -- pending, approved, rejected, completed, failed
    created_at TEXT DEFAULT (datetime('now')),
    scheduled_at TEXT
);

CREATE TABLE IF NOT EXISTS completed_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action_type TEXT NOT NULL,
    target_url TEXT,
    target_name TEXT,
    payload TEXT,
    result TEXT,
    completed_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    linkedin_url TEXT UNIQUE,
    name TEXT,
    headline TEXT,
    company TEXT,
    location TEXT,
    connection_status TEXT,  -- none, pending, connected
    last_messaged TEXT,
    notes TEXT,
    synced_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    linkedin_job_id TEXT UNIQUE,
    title TEXT,
    company TEXT,
    company_url TEXT,
    location TEXT,
    remote_type TEXT,              -- on_site | remote | hybrid
    url TEXT,
    apply_url TEXT,                -- external başvuru linki
    apply_type TEXT,               -- easy_apply | external
    description TEXT,
    required_skills TEXT,          -- JSON array
    preferred_skills TEXT,         -- JSON array
    experience_level TEXT,
    salary_range TEXT,
    applicant_count INTEGER,
    posted_at TEXT,
    match_score REAL,
    match_breakdown TEXT,          -- JSON: hangi kriterde kaç puan
    applied INTEGER DEFAULT 0,
    applied_at TEXT,
    status TEXT DEFAULT 'found',   -- found | skipped | applied | interview | offer | rejected | withdrawn
    cover_letter TEXT,
    form_answers TEXT,             -- JSON: doldurduğumuz cevaplar
    notes TEXT,
    alert_id TEXT,
    found_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS job_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id TEXT UNIQUE,
    keywords TEXT,
    location TEXT,
    filters TEXT,
    frequency TEXT,                -- daily | weekly
    last_checked TEXT,
    active INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS user_profile (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE,
    value TEXT,
    updated_at TEXT DEFAULT (datetime('now'))
);
"""

class Database:
    def __init__(self, db_path: str):
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()
    
    def get_daily_count(self, action_type: str) -> int:
        today = date.today().isoformat()
        cursor = self.conn.execute(
            "SELECT COUNT(*) FROM completed_actions WHERE action_type=? AND DATE(completed_at)=?",
            (action_type, today)
        )
        return cursor.fetchone()[0]
    
    def log_action(self, action_type: str, target_url: str, target_name: str, result: str):
        self.conn.execute(
            "INSERT INTO completed_actions (action_type, target_url, target_name, result) VALUES (?,?,?,?)",
            (action_type, target_url, target_name, result)
        )
        self.conn.commit()
```

---

## linkedin/jobs.py — Tam Modül İskeleti

```python
"""
LinkedIn İş Arama & Başvuru Modülü
OpenClaw üzerinden Playwright ile çalışır.
"""

import json
import re
from typing import Optional
from datetime import datetime
from core.browser import Browser
from core.database import Database
from core.rate_limiter import RateLimiter
from core.human_loop import HumanApproval

class JobManager:
    BASE_URL = "https://www.linkedin.com/jobs/search/"
    
    def __init__(self, browser: Browser, db: Database, limiter: RateLimiter, approval: HumanApproval):
        self.browser = browser
        self.db = db
        self.limiter = limiter
        self.approval = approval

    # ─────────────────────────────────────────────
    # ARAMA
    # ─────────────────────────────────────────────

    def search_jobs(self, keywords: list[str], location: str, filters: dict) -> list[dict]:
        """
        Verilen parametrelerle LinkedIn iş araması yapar.
        Birden fazla keyword için ayrı aramalar yapar, sonuçları birleştirir.
        """
        can, msg = self.limiter.can_perform('search')
        if not can:
            raise Exception(f"Rate limit: {msg}")
        
        all_jobs = []
        seen_ids = set()
        
        for keyword in keywords:
            url = self._build_search_url(keyword, location, filters)
            jobs = self._scrape_search_results(url, max_results=30)
            
            for job in jobs:
                if job['linkedin_job_id'] not in seen_ids:
                    seen_ids.add(job['linkedin_job_id'])
                    all_jobs.append(job)
            
            self.limiter.human_delay('search')
        
        return all_jobs

    def _build_search_url(self, keyword: str, location: str, filters: dict) -> str:
        """LinkedIn arama URL'si oluştur."""
        params = {
            "keywords": keyword,
            "location": location,
            "f_TPR": self._date_filter(filters.get("date_posted", "past_week")),
            "f_E": self._experience_filter(filters.get("experience_level", [])),
            "f_JT": self._job_type_filter(filters.get("job_type", [])),
            "f_WT": self._remote_filter(filters.get("remote", "")),
        }
        if filters.get("easy_apply_only"):
            params["f_LF"] = "f_AL"
        return self.BASE_URL + "?" + "&".join(f"{k}={v}" for k,v in params.items() if v)

    def _scrape_search_results(self, url: str, max_results: int = 30) -> list[dict]:
        """
        Arama sonuç sayfasını scrape et.
        Playwright ile infinite scroll yaparak ilanları topla.
        """
        self.browser.navigate(url)
        jobs = []
        
        # Sayfayı aşağı kaydırarak ilanları yükle
        while len(jobs) < max_results:
            new_jobs = self.browser.extract_elements(".job-card-container", {
                "linkedin_job_id": "data-job-id",
                "title": ".job-card-list__title",
                "company": ".job-card-container__company-name",
                "location": ".job-card-container__metadata-item",
                "apply_type": ".job-card-container__apply-method",
                "posted_at": "time[datetime]",
            })
            
            if not new_jobs:
                break
                
            jobs.extend(new_jobs)
            self.browser.scroll_down()
            self.limiter.human_delay()
        
        return jobs[:max_results]

    # ─────────────────────────────────────────────
    # İLAN DETAYI
    # ─────────────────────────────────────────────

    def get_job_detail(self, job_id: str) -> dict:
        """
        İlanın detay sayfasını çek. Tam iş tanımı, beceriler, şirket bilgisi.
        """
        url = f"https://www.linkedin.com/jobs/view/{job_id}/"
        self.browser.navigate(url)
        self.limiter.human_delay()
        
        detail = self.browser.extract_page_data({
            "title": "h1.top-card-layout__title",
            "company": "a.topcard__org-name-link",
            "company_url": "a.topcard__org-name-link@href",
            "location": "span.topcard__flavor--bullet",
            "applicant_count": "span.num-applicants__caption",
            "posted_at": "span.posted-time-ago__text",
            "description": "div.show-more-less-html__markup",
            "apply_type": "button.jobs-apply-button@data-control-name",
            "apply_url": "a.apply-button@href",  # external için
        })
        
        # Beceri etiketlerini çek
        detail['required_skills'] = self.browser.extract_list(
            "li.job-details-skill-match-status-list__unmatched-skill"
        )
        
        # Şirket büyüklüğü
        detail['company_size'] = self.browser.extract_text(
            "span.jobs-unified-top-card__job-insight-view-model-secondary"
        )
        
        return detail

    # ─────────────────────────────────────────────
    # UYGUNLUK SKORU
    # ─────────────────────────────────────────────

    def calculate_match_score(self, job: dict, user_profile: dict) -> tuple[float, dict]:
        """
        İlan ile kullanıcı profili arasındaki uyum skorunu hesapla.
        Returns: (total_score, breakdown_dict)
        """
        breakdown = {}
        
        # Beceri uyumu (40 puan)
        user_skills = set(s.lower() for s in user_profile.get('skills', []))
        job_skills = set(s.lower() for s in job.get('required_skills', []))
        if job_skills:
            match_ratio = len(user_skills & job_skills) / len(job_skills)
            breakdown['skill_match'] = round(match_ratio * 40, 1)
        else:
            breakdown['skill_match'] = 20  # beceri listesi yoksa orta puan
        
        # Deneyim uyumu (25 puan)
        user_years = user_profile.get('years_experience', 0)
        job_level = job.get('experience_level', '')
        breakdown['experience_match'] = self._score_experience(user_years, job_level)
        
        # Lokasyon uyumu (15 puan)
        user_remote_pref = user_profile.get('remote_preference', 'any')
        job_remote = job.get('remote_type', 'on_site')
        breakdown['location_match'] = self._score_location(user_remote_pref, job_remote)
        
        # Unvan uyumu (10 puan)
        user_title = user_profile.get('current_title', '').lower()
        job_title = job.get('title', '').lower()
        common_words = set(user_title.split()) & set(job_title.split())
        breakdown['title_match'] = min(10, len(common_words) * 3)
        
        # Tazelik bonusu (5 puan)
        try:
            posted = datetime.fromisoformat(job.get('posted_at', ''))
            days_old = (datetime.now() - posted).days
            breakdown['recency_bonus'] = 5 if days_old <= 3 else (3 if days_old <= 7 else 0)
        except:
            breakdown['recency_bonus'] = 0
        
        total = sum(breakdown.values())
        return round(total, 1), breakdown

    def _score_experience(self, user_years: int, job_level: str) -> float:
        level_ranges = {
            'internship': (0, 1),
            'entry': (0, 2),
            'associate': (1, 4),
            'mid_senior': (3, 8),
            'senior': (5, 15),
            'director': (10, 30),
        }
        min_y, max_y = level_ranges.get(job_level, (0, 30))
        if min_y <= user_years <= max_y:
            return 25
        elif user_years < min_y:
            return max(0, 25 - (min_y - user_years) * 5)
        else:
            return max(15, 25 - (user_years - max_y) * 3)

    def _score_location(self, user_pref: str, job_type: str) -> float:
        matrix = {
            ('remote', 'remote'): 15,
            ('remote', 'hybrid'): 10,
            ('remote', 'on_site'): 3,
            ('hybrid', 'hybrid'): 15,
            ('hybrid', 'remote'): 12,
            ('hybrid', 'on_site'): 8,
            ('on_site', 'on_site'): 15,
            ('on_site', 'hybrid'): 10,
            ('on_site', 'remote'): 8,
            ('any', 'remote'): 15,
            ('any', 'hybrid'): 15,
            ('any', 'on_site'): 15,
        }
        return matrix.get((user_pref, job_type), 10)

    # ─────────────────────────────────────────────
    # BAŞVURU — EASY APPLY
    # ─────────────────────────────────────────────

    def easy_apply(self, job_id: str, user_profile: dict, approval: HumanApproval) -> bool:
        """
        LinkedIn Easy Apply ile başvuru yap.
        Kullanıcı onayı olmadan ASLA tamamlama.
        """
        # Daha önce başvurulmuş mu?
        if self.db.is_already_applied(job_id):
            print(f"⚠️  Job {job_id} için zaten başvurulmuş. Atlıyorum.")
            return False
        
        # Rate limit
        can, msg = self.limiter.can_perform('job_apply')
        if not can:
            raise Exception(f"Rate limit: {msg}")
        
        # İlan detayını al
        job = self.get_job_detail(job_id)
        
        # Easy Apply butonuna tıkla
        self.browser.click("button.jobs-apply-button")
        self.limiter.human_delay()
        
        # Form alanlarını tespit et
        form_fields = self._detect_form_fields()
        
        # Otomatik doldurulabilecekler
        auto_fill = {
            "phone": user_profile.get('phone'),
            "email": user_profile.get('email'),
            "first_name": user_profile.get('first_name'),
            "last_name": user_profile.get('last_name'),
        }
        
        # Kullanıcıdan cevap gerektiren alanlar
        manual_fields = [f for f in form_fields if f['key'] not in auto_fill]
        
        if manual_fields:
            print("\n📝 Form'da şu alanları doldurmanız gerekiyor:")
            answers = {}
            for field in manual_fields:
                print(f"  • {field['label']} ({field['type']})")
                answers[field['key']] = input(f"    Cevabınız: ")
        else:
            answers = {}
        
        # Kapak mektubu gerekiyor mu?
        cover_letter = None
        if self._requires_cover_letter():
            cover_letter = self._generate_cover_letter(job, user_profile)
            print("\n📄 KAPAK MEKTUBU TASLAĞU:")
            print("-" * 50)
            print(cover_letter)
            print("-" * 50)
            choice = input("\n[e=onayla / d=düzenle / h=geç]: ").lower()
            if choice == 'd':
                cover_letter = input("Düzenlenmiş metni yapıştırın:\n")
            elif choice == 'h':
                cover_letter = None
        
        # Son onay
        confirmed = approval.request_approval({
            "type": "easy_apply",
            "target": job.get('company'),
            "details": {
                "title": job.get('title'),
                "company": job.get('company'),
                "location": job.get('location'),
                "has_cover_letter": cover_letter is not None,
                "manual_answers": len(answers),
            }
        })
        
        if not confirmed:
            self.browser.click("button[aria-label='Dismiss']")  # formu kapat
            return False
        
        # Formu doldur ve gönder
        self._fill_and_submit(auto_fill | answers, cover_letter)
        
        # Kaydet
        self.db.log_job_application(job_id, job, cover_letter, answers)
        self.limiter.human_delay('job_apply')
        
        print(f"✅ Başvuru tamamlandı: {job['title']} @ {job['company']}")
        return True

    def _generate_cover_letter(self, job: dict, user_profile: dict) -> str:
        """
        Claude API kullanarak kişiselleştirilmiş kapak mektubu oluştur.
        Not: Bu fonksiyon Claude Code'un kendi yeteneğini kullanır,
        ayrı bir API çağrısı gerekmez.
        """
        # Claude Code burada job description ve user_profile'ı analiz ederek
        # kişiselleştirilmiş bir kapak mektubu üretir (max 300 kelime)
        template = f"""
        Şunları göz önünde bulundurarak kapak mektubu yaz:
        - Pozisyon: {job.get('title')} @ {job.get('company')}
        - İş tanımındaki öne çıkan gereksinimler: {job.get('description', '')[:500]}
        - Kullanıcının güçlü yönleri: {user_profile.get('skills', [])}
        - Deneyim: {user_profile.get('years_experience')} yıl
        
        Kurallar:
        - Max 300 kelime
        - Samimi ve kişisel ton
        - Şirkete özel bir detay mutlaka ekle
        - Klişe başlangıçlardan kaçın ("Merhaba, başvuruyorum" gibi)
        """
        # Claude Code bu prompt'u kendi yetenekleriyle işler
        return "[Claude tarafından oluşturulan kapak mektubu]"

    def _detect_form_fields(self) -> list[dict]:
        """Easy Apply formundaki tüm alanları tespit et."""
        fields = self.browser.extract_form_fields("div.jobs-easy-apply-content")
        return [
            {
                "key": f.get('name', ''),
                "label": f.get('label', ''),
                "type": f.get('type', 'text'),  # text | select | radio | checkbox | textarea
                "required": f.get('required', False),
                "options": f.get('options', []),  # select/radio için
            }
            for f in fields
        ]

    def _requires_cover_letter(self) -> bool:
        """Formda kapak mektubu alanı var mı?"""
        return self.browser.element_exists("textarea[name*='cover']") or \
               self.browser.element_exists("div[data-field='cover_letter']")

    def _fill_and_submit(self, answers: dict, cover_letter: Optional[str]):
        """Form alanlarını doldur ve gönder."""
        for key, value in answers.items():
            if value:
                self.browser.fill_field(f"[name='{key}']", value)
                self.limiter.human_delay()
        
        if cover_letter:
            self.browser.fill_field("textarea[name*='cover']", cover_letter)
            self.limiter.human_delay()
        
        # Çok adımlı formları geç (Next → Next → Submit)
        while self.browser.element_exists("button[aria-label='Continue to next step']"):
            self.browser.click("button[aria-label='Continue to next step']")
            self.limiter.human_delay()
        
        # Son gönder
        self.browser.click("button[aria-label='Submit application']")

    # ─────────────────────────────────────────────
    # JOB ALERTS
    # ─────────────────────────────────────────────

    def set_job_alert(self, keywords: list[str], location: str, frequency: str = "daily"):
        """LinkedIn'de iş uyarısı kur ve DB'ye kaydet."""
        # LinkedIn'de uyarı kur
        search_url = self._build_search_url(keywords[0], location, {})
        self.browser.navigate(search_url)
        
        if self.browser.element_exists("button[data-control-name='create_job_alert']"):
            self.browser.click("button[data-control-name='create_job_alert']")
            alert_id = f"alert_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            
            self.db.save_job_alert(alert_id, keywords, location, frequency)
            print(f"✅ İş uyarısı kuruldu: {', '.join(keywords)} — {location}")
            return alert_id
        else:
            print("⚠️  İş uyarısı kurulamadı")
            return None

    def check_job_alerts(self) -> list[dict]:
        """Kayıtlı tüm job alert'leri kontrol et, yeni ilanları getir."""
        alerts = self.db.get_active_alerts()
        new_jobs = []
        
        for alert in alerts:
            keywords = json.loads(alert['keywords'])
            location = alert['location']
            last_checked = alert['last_checked'] or "past_week"
            
            jobs = self.search_jobs(keywords, location, {
                "date_posted": "past_24h" if last_checked else "past_week"
            })
            
            for job in jobs:
                if not self.db.job_exists(job['linkedin_job_id']):
                    job['alert_id'] = alert['alert_id']
                    new_jobs.append(job)
            
            self.db.update_alert_timestamp(alert['alert_id'])
        
        return new_jobs

    # ─────────────────────────────────────────────
    # ŞİRKET ARAŞTIRMASI
    # ─────────────────────────────────────────────

    def research_company(self, company_url: str) -> dict:
        """Başvuru öncesi şirket hakkında bilgi topla."""
        self.browser.navigate(company_url)
        self.limiter.human_delay()
        
        info = self.browser.extract_page_data({
            "name": "h1.org-top-card-summary__title",
            "industry": "span.org-top-card-summary__industry",
            "size": "span.org-top-card-summary-info-list__info-item",
            "description": "p.org-about-module__description",
            "website": "a.org-about-module__website",
            "founded": "span.org-about-company-module__founded",
            "specialties": "span.org-about-company-module__specialities",
        })
        
        # Ortak bağlantıları bul
        info['mutual_connections'] = self._get_mutual_connections(company_url)
        
        # Son iş ilanları (bu şirketin ne kadar işe alım yaptığını gösterir)
        info['recent_job_count'] = self.db.count_recent_jobs(company_url, days=30)
        
        return info

    def _get_mutual_connections(self, company_url: str) -> list[dict]:
        """Bu şirkette çalışan ortak bağlantıları bul."""
        employees_url = company_url.rstrip('/') + "/people/"
        self.browser.navigate(employees_url)
        self.limiter.human_delay()
        
        mutual = self.browser.extract_elements(".org-people-profile-card--mutual", {
            "name": ".org-people-profile-card__profile-title",
            "title": ".org-people-profile-card__profile-subtitle",
            "profile_url": "a@href",
        })
        return mutual[:5]  # max 5 ortak bağlantı göster

    # ─────────────────────────────────────────────
    # BAŞVURU TAKİBİ
    # ─────────────────────────────────────────────

    def get_application_tracker(self) -> dict:
        """Tüm başvuruların özet tablosunu getir."""
        apps = self.db.get_all_applications()
        
        summary = {
            "total": len(apps),
            "applied": sum(1 for a in apps if a['status'] == 'applied'),
            "interview": sum(1 for a in apps if a['status'] == 'interview'),
            "offer": sum(1 for a in apps if a['status'] == 'offer'),
            "rejected": sum(1 for a in apps if a['status'] == 'rejected'),
            "no_response_14d": [],  # 14 günden fazla haber yok
        }
        
        for app in apps:
            if app['status'] == 'applied' and app['applied_at']:
                applied_date = datetime.fromisoformat(app['applied_at'])
                days_passed = (datetime.now() - applied_date).days
                if days_passed >= 14:
                    summary['no_response_14d'].append(app)
        
        return summary

    def update_application_status(self, job_id: str, new_status: str, notes: str = ""):
        """
        Başvuru durumunu güncelle.
        Kullanıcı LinkedIn'den cevap alınca bu fonksiyonu çağır.
        """
        valid_statuses = ['applied', 'interview', 'offer', 'rejected', 'withdrawn']
        if new_status not in valid_statuses:
            raise ValueError(f"Geçersiz status: {new_status}")
        
        self.db.update_job_status(job_id, new_status, notes)
        print(f"✅ Başvuru durumu güncellendi: {job_id} → {new_status}")

    # ─────────────────────────────────────────────
    # YARDIMCI FONKSİYONLAR
    # ─────────────────────────────────────────────

    def _date_filter(self, period: str) -> str:
        mapping = {"past_24h": "r86400", "past_week": "r604800", "past_month": "r2592000"}
        return mapping.get(period, "r604800")

    def _experience_filter(self, levels: list) -> str:
        mapping = {"internship": "1", "entry": "2", "associate": "3",
                   "mid_senior": "4", "senior": "5", "director": "6"}
        return ",".join(mapping[l] for l in levels if l in mapping)

    def _job_type_filter(self, types: list) -> str:
        mapping = {"full_time": "F", "part_time": "P", "contract": "C",
                   "temporary": "T", "internship": "I", "volunteer": "V"}
        return ",".join(mapping[t] for t in types if t in mapping)

    def _remote_filter(self, remote: str) -> str:
        mapping = {"on_site": "1", "remote": "2", "hybrid": "3"}
        return mapping.get(remote, "")
```

---

## Güvenlik Kuralları

### LinkedIn Tespitinden Korunma

```
1. HER ZAMAN rate limit'e uy (DAILY_LIMITS'i aşma)
2. İşlemler arası insan benzeri gecikmeler ekle
3. Günlük oturum süresi: max 4 saat aktif kullanım
4. Aynı işlemi seri yapma (connection isteği > yorum > mesaj değil)
5. Hafta sonları aktiviteyi azalt
6. Session cookie'leri kaydet, her seferinde login yapma
```

### Credential Güvenliği

```
- .env dosyasını asla git'e commit etme
- .gitignore'a ekle: .env, data/, *.db, session.json
- Şifreyi kodun içine yazma
- API key'leri environment variable olarak kullan
```

---

## Claude Code Komut Örnekleri

### Günlük Kullanım

```bash
# Profil bilgilerini getir
"LinkedIn profilimi oku ve özet çıkar"

# Basit iş arama
"Python developer pozisyonlarını İstanbul'da ara, son 1 hafta içinde yayınlanmış"

# Filtreli iş arama + eşleştirme
"Backend engineer ilanlarını ara: remote veya hibrit, mid-senior/senior, 
 kullanıcı profilimle eşleştir ve skoru 70+ olanları listele"

# Şirket araştırmalı başvuru
"TechCorp iş ilanına başvurmadan önce şirketi araştır, 
 ortak bağlantılarım var mı bak, sonra başvuru kararı ver"

# Kapak mektuplu Easy Apply
"Job ID 1234567'ye Easy Apply ile başvur, 
 kişiselleştirilmiş kapak mektubu yaz ve bana göster"

# Toplu başvuru planı
"Bu hafta çıkan Python backend ilanlarını tara, 
 uygunluk skoru 80+ olanları listele, onayladıklarıma başvur"

# Job alert kur
"'senior python developer' ve 'backend engineer' için 
 İstanbul + remote ilanlarını günlük takip et"

# Başvuru takibi
"Başvuru durumumu göster: hangi ilanlar cevap vermedi, 
 hangileri 14 günü geçti"

# Durum güncelleme
"TechCorp başvurusunu 'interview' olarak güncelle, 
 not: 'teknik mülakat 25 Şubat Pazartesi'"
```

### Batch İşlemler

```bash
# Haftalık iş arama raporu
"Bu haftaki iş arama raporumu hazırla:
 - Yeni ilanları tara (son 7 gün)
 - Uygunluk skorlarını hesapla
 - Top 10 ilanı listele
 - Geçen haftaki başvurulara cevap geldi mi kontrol et"

# Tam iş arama kampanyası
"İş arama kampanyası başlat:
 Hedef: 5 başvuru bu hafta
 Kriterler: Python/FastAPI, 5+ yıl, remote veya İstanbul hibrit
 Şirket büyüklüğü: startup veya mid-size (50-1000 çalışan)
 Günde max 2 başvuru, her birini bana onayla"
```

---

## Hata Yönetimi

```python
# Claude Code şu hataları yakalamalı:

HANDLED_ERRORS = {
    "LoginRequired": "Session sona erdi, yeniden giriş yap",
    "RateLimitExceeded": "Limit aşıldı, yarın devam et",
    "ProfileNotFound": "Profil bulunamadı veya gizli",
    "AlreadyConnected": "Zaten bağlısınız, atla",
    "NetworkError": "Bağlantı hatası, 30 saniye bekle ve tekrar dene (max 3 deneme)",
    "CaptchaDetected": "CAPTCHA algılandı! Dur ve kullanıcıya bildir",
    "AccountRestricted": "Hesap kısıtlandı! HEMEN dur ve kullanıcıyı bildir"
}
```

---

## Test Çalıştırma

```bash
# Dry-run modu (gerçek işlem yapma, sadece simüle et)
python -m pytest tests/ -v

# Tekil modül testi
python linkedin/profile.py --dry-run

# Rate limit testi
python core/rate_limiter.py --test
```

---

## Geliştirme Öncelikleri

**Faz 1 — Temel Altyapı:**
- [ ] OpenClaw bağlantısı ve auth modülü
- [ ] Database şeması (genişletilmiş jobs + job_alerts tabloları)
- [ ] Human-in-the-loop mekanizması
- [ ] Rate limiter
- [ ] `data/user_profile.json` oluşturma sihirbazı

**Faz 2 — LinkedIn Modülleri:**
- [ ] Profil okuma/güncelleme
- [ ] Kişi & iş araması
- [ ] Bağlantı yönetimi
- [ ] Mesajlaşma

**Faz 3 — İş Arama & Başvuru (Ana Özellik):**
- [ ] `linkedin/jobs.py` — Tam modül implementasyonu
- [ ] Uygunluk skoru motoru
- [ ] Easy Apply otomasyonu (form tespiti + doldurma)
- [ ] Kapak mektubu oluşturma
- [ ] Şirket araştırması
- [ ] Job alert sistemi
- [ ] Başvuru takip tablosu

**Faz 4 — Otomasyon & Raporlama:**
- [ ] Günlük iş arama özeti
- [ ] Haftalık başvuru raporu
- [ ] Ağ büyütme kampanyaları
- [ ] Feed etkileşimleri
- [ ] 14 günlük takip hatırlatıcısı

---

## Önemli Notlar

> ⚠️ **LinkedIn ToS Uyarısı:** Bu sistem LinkedIn'in kullanım şartlarıyla çelişebilir. Kişisel kullanım için ve düşük hızda kullan. Ticari amaçlı kullanma.

> 🔒 **Hesap Güvenliği:** `CaptchaDetected` veya `AccountRestricted` hatası alırsan HEMEN dur. Birkaç gün manuel kullan.

> 📊 **Log Takibi:** `data/linkedin.db`'yi düzenli kontrol et. Anormal aktivite görürsen hızı düşür.
