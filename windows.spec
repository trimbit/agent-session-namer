# Build both programs against one private runtime.
a = Analysis(['app.py'], pathex=[], binaries=[], datas=[], hiddenimports=['gui'], hookspath=[],
             runtime_hooks=[], excludes=['unittest'], noarchive=False)
pyz = PYZ(a.pure)
ui = EXE(pyz, a.scripts, [], exclude_binaries=True, name='AgentSessionNamer', console=False, upx=False)
cli = EXE(pyz, a.scripts, [], exclude_binaries=True, name='asn', console=True, upx=False)
bundle = COLLECT(ui,cli,a.binaries,a.datas,strip=False,upx=False,name='AgentSessionNamer')
