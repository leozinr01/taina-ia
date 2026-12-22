"""Testes de fumaca (sem rede, sem banco): funcoes puras e carga dos modulos.

Rodar:  pytest    (a raiz 'src' ja esta no pythonpath via pyproject.toml)
"""

from tai import db, search


def test_hash_de_senha_confere():
    guardado = db._hash_senha("segredo123")
    assert "$" in guardado
    assert db._confere_senha("segredo123", guardado)
    assert not db._confere_senha("errada", guardado)


def test_hash_formato_invalido_nao_quebra():
    assert db._confere_senha("qualquer", "sem-cifrao") is False


def test_visivel_regras_de_empresa():
    # usuario global (None) ve tudo
    assert db.visivel(1, None) is True
    # item sem empresa e visivel para qualquer um
    assert db.visivel(None, 5) is True
    # mesma empresa ve; empresa diferente nao ve
    assert db.visivel(5, 5) is True
    assert db.visivel(5, 9) is False


def test_quebrar_divide_em_pedacos():
    pedacos = db._quebrar("a" * 2000, tam=800)
    assert [len(p) for p in pedacos] == [800, 800, 400]
    assert db._quebrar("") == []


def test_cosseno():
    assert search._cosseno([1, 0], [1, 0]) == 1.0
    assert search._cosseno([1, 0], [0, 1]) == 0.0
    assert search._cosseno([], []) == 0.0
