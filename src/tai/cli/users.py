# Cria e lista usuarios pelo terminal (sem tela de cadastro).
# Funciona igual nos dois backends (SQLite ou Postgres) — usa a API do db, nao SQL cru.
# Uso:
#   python -m tai.cli.users add <usuario> <senha> "<nome>" <papel>
#       papel = tecnico  ou  supervisor
#       ex: python -m tai.cli.users add joao 1234 "João Silva" tecnico
#   python -m tai.cli.users list
#   python -m tai.cli.users senha <usuario> <nova_senha>     (troca a senha)
#   python -m tai.cli.users del <usuario>                    (remove o usuario)
#   python -m tai.cli.users empresa <usuario> <empresa_id>   (limita a uma empresa; 0 = ver tudo)
#   python -m tai.cli.users empresas                          (lista as empresas e seus ids)

import sys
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
        if any(u["usuario"] == usuario for u in banco.listar_usuarios()):
            print(f"Ja existe um usuario '{usuario}'."); return
        banco.criar_usuario(nome, usuario, senha, papel)
        print(f"Usuario criado: {usuario} ({papel}) - {nome}")

    elif cmd == "list":
        linhas = banco.listar_usuarios()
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
        if banco.atualizar_senha(usuario, nova):
            print(f"Senha de '{usuario}' atualizada.")
        else:
            print(f"Usuario '{usuario}' nao encontrado.")

    elif cmd == "del":
        if len(sys.argv) < 3:
            print("Uso: python -m tai.cli.users del <usuario>"); return
        usuario = sys.argv[2]
        print(f"Removido '{usuario}'." if banco.deletar_usuario(usuario)
              else f"Usuario '{usuario}' nao encontrado.")

    else:
        print(__doc__)

if __name__ == "__main__":
    main()
