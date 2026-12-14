# -*- mode: python ; coding: utf-8 -*-
# PyInstaller tarifi — pcc-core (ONEDIR; signals §13 dersi: onefile her açılışta açılır, yavaş ve AV dostu değil).
# Konsol uygulaması olarak derlenir (windowed kipte sys.stdout=None olur ve el sıkışma bozulur);
# pencere, kabuk tarafından CREATE_NO_WINDOW ile gizlenir.
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = (
    collect_submodules("pcc")
    + collect_submodules("uvicorn")
    + ["uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto", "uvicorn.lifespan.on"]
    # Tarayıcı: zstd C uzantısı ve httpx2'nin işlev içinde içe aktardığı Windows sertifika deposu köprüsü.
    + ["zstandard.backend_c", "truststore"]
    # İndeksleme (Faz 19): Chrome DevTools bağlantısı işlev içinde içe aktarılır.
    + collect_submodules("websocket")
)
datas = collect_data_files("pcc", includes=["db/migrations/*.sql", "db/baseline.sql", "locales/*.json", "strategy/builtin/*.yaml",
                                           "rules/suite/*.yaml", "rules/fixtures/*.html"])

a = Analysis(
    ["src/pcc/__main__.py"],
    pathex=["src"],
    hiddenimports=hiddenimports,
    datas=datas,
    excludes=["tkinter", "unittest", "pydoc_data", "test"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="pcc-core",
    console=True,
    icon="../apps/desktop/src-tauri/icons/icon.ico",
    upx=False,
    version=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="pcc-core", upx=False)
