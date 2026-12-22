# Cria e lista usuarios pelo terminal (sem tela de cadastro).
# Uso:
#   python -m tai.cli.users add <usuario> <senha> "<nome>" <papel>
#       papel = tecnico  ou  supervisor
#       ex: python -m tai.cli.users add joao 1234 "João Silva" tecnico
#   python -m tai.cli.users list
#   python -m tai.cli.users senha <usuario> <nova_senha>     (troca a senha)
#   python -m tai.cli.users del <usuario>                    (remove o usuario)
#   python -m tai.cli.users empresa <usuario> <empresa_id>   (limita o usuario a uma empresa; use 0 para "ver tudo")
#   python -m tai.cli.users empresas                          (lista as empresas e seus ids)

import sys, sqlite3
from .. import db as banco

def main():
    banco.iniciar()
    if len(sys.argv) < 2:
        print(__doc__); return
    cmd = sys.argv[1]

    if cmd == "add":
        if len(sys.argv) < 6:
            print("Uso: python -m tai.cli.users add <usuario> <senha> \"<nome>\" <tecnico|supervisor>"); return
        usuario, senha, nome, papel = sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5]
        if papel not in ("tecnico", "supervisor"):
            print("Papel deve ser 'tecnico' ou 'supervisor'."); return
        try:
            banco.criar_usuario(nome, usuario, senha, papel)
            print(f"Usuario criado: {usuario} ({papel}) - {nome}")
        except sqlite3.IntegrityError:
            print(f"Ja existe um usuario '{usuario}'.")

    elif cmd == "list":
        with banco.conectar() as c:
            linhas = c.execute("SELECT usuario, nome, papel, empresa_id FROM usuarios ORDER BY id").fetchall()
        if not linhas:
            print("Nenhum usuario cadastrado.")
        for r in linhas:
            emp = "todas" if r["empresa_id"] in (None, 0) else f"empresa {r['empresa_id']}"
            print(f"  {r['usuario']:<16} {r['papel']:<12} {emp:<12} {r['nome']}")

    elif cmd == "empresas":
        for e in banco.listar_estrutura():
            print(f"  id {e['id']}: {e['nome']}")

    elif cmd == "empresa":
        if len(sys.argv) < 4:
            print("Uso: python -m tai.cli.users empresa <usuario> <empresa_id>  (0 = ver tudo)"); return
        usuario, eid = sys.argv[2], int(sys.argv[3])
        n = banco.definir_empresa_usuario(usuario, None if eid == 0 else eid)
        print(f"'{usuario}' agora ve {'todas as empresas' if eid==0 else 'a empresa '+str(eid)}." if n
              else f"Usuario '{usuario}' nao encontrado.")

    elif cmd == "senha":
        if len(sys.argv) < 4:
            print("Uso: python -m tai.cli.users senha <usuario> <nova_senha>"); return
        usuario, nova = sys.argv[2], sys.argv[3]
        with banco.conectar() as c:
            existe = c.execute("SELECT 1 FROM usuarios WHERE usuario=?", (usuario,)).fetchone()
            if not existe:
                print(f"Usuario '{usuario}' nao encontrado."); return
            c.execute("UPDATE usuarios SET senha=? WHERE usuario=?", (banco._hash_senha(nova), usuario))
        print(f"Senha de '{usuario}' atualizada.")

    elif cmd == "del":
        if len(sys.argv) < 3:
            print("Uso: python -m tai.cli.users del <usuario>"); return
        usuario = sys.argv[2]
        with banco.conectar() as c:
            cur = c.execute("DELETE FROM usuarios WHERE usuario=?", (usuario,))
        print(f"Removido '{usuario}'." if cur.rowcount else f"Usuario '{usuario}' nao encontrado.")

    else:
        print(__doc__)

if __name__ == "__main__":
    main()
