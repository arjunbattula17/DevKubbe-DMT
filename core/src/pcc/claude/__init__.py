# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Claude/Terminal entegrasyonu (Faz 14): görev paketi, güvenlik politikası, onay kuyruğu, kill switch.

Bu fazda GERÇEK bir klonlama yapılmaz ve GERÇEK bir `claude` CLI süreci başlatılmaz. Burada kodlanan
katmanlar (yetenek kaldırma, komut/yol izin denetimi, diff kapsam denetimi, onay kuyruğu, kill switch)
ileride gerçek yürütmeyi kuracak fazın altyapısıdır; `policy.POLICY_VERSION` kullanıcı açık onayıyla
gerçek yürütme açılınca yükseltilir.
"""

from __future__ import annotations
