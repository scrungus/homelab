from notes import *
from tempfile import TemporaryDirectory

with TemporaryDirectory() as folder:
    state = Path(folder)
    root = state/"vault"
    root.mkdir()
    a = root/"Birds.md"
    a.write_bytes("---\r\naliases: [Aves]\r\ntags: [biology]\r\n---\r\n# Café 🦜\r\nRavens cache food. #bird\r\n".encode())
    (root/".obsidian").mkdir()
    (root/".obsidian/bad.md").write_text("excluded")
    (root/"bad.json").write_text("excluded")
    db = state/"jev.db"
    def run(n):
        result = reconcile(root,state)
        print(result,flush=True)
        assert result["indexed"] == n and not result["failed"]
        return result["generated"]
    assert run(1) == 1
    assert run(1) == 0
    b = root/"Tree.md"
    b.write_text("An oak provides shade for [[Aves]].")
    assert run(2) == 1
    def bird():
        return engine(db,"card_lookup",query="biology")["candidates"][0]
    first = bird()
    assert first["card"]["backlinks"] == ["Tree.md"]
    claim = first["card"]["claims"][0]
    assert a.read_bytes()[claim["start"]:claim["end"]].decode().strip() == "Ravens cache food. #bird"
    a.rename(root/"Corvids.md")
    assert run(2) == 0 and bird()["id"] == first["id"]
    b.write_text("An oak is a deciduous tree.")
    assert run(2) == 1 and not bird()["card"]["backlinks"]
    b.unlink()
    assert run(1) == 0 and engine(db,"stats")["documents"] == 1
    for cmd in (["cat",root/"Corvids.md"],["rg","Ravens",root],["find",root,"-name","*.md"]):
        assert b"Ravens" in subprocess.check_output(cmd) if cmd[0] != "find" else b"Corvids.md" in subprocess.check_output(cmd)
    print("PASS")
