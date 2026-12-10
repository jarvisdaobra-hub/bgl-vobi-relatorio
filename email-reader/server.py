"""Authenticated read-only MCP tools for one professional mailbox."""
import base64
import os
import ssl
from contextlib import contextmanager
from email import policy
from email.parser import BytesParser

from fastmcp import FastMCP
from fastmcp.server.auth.providers.github import GitHubProvider
from fastmcp.server.dependencies import get_access_token
from imapclient import IMAPClient


@contextmanager
def mailbox(folder=None):
    token = get_access_token()
    if not token or token.claims.get("login") != "jarvisdaobra-hub":
        raise PermissionError("Conta sem acesso à caixa.")
    with IMAPClient(os.environ["IMAP_HOST"], ssl_context=ssl.create_default_context(),
                    port=993, ssl=True, timeout=30) as client:
        client.login(os.environ["IMAP_USER"], os.environ["IMAP_PASSWORD"])
        if folder is not None:
            client.select_folder(folder, readonly=True)
        yield client


def parse(data):
    return BytesParser(policy=policy.default).parsebytes(data)


def message(client, uid):
    size = client.fetch([uid], ["RFC822.SIZE"]).get(uid, {}).get(b"RFC822.SIZE")
    if size is None:
        raise ValueError("Mensagem indisponível.")
    if size > 32 * 1024 * 1024:
        raise ValueError("Mensagem acima do limite de 32 MiB.")
    return parse(client.fetch([uid], ["BODY.PEEK[]"])[uid][b"BODY[]"])


def register(server):
    @server.tool
    def listar_pastas() -> list[str]:
        """Liste as pastas selecionáveis da caixa profissional."""
        with mailbox() as client:
            return [name for flags, _, name in client.list_folders()
                    if b"\\noselect" not in [flag.lower() for flag in flags]]

    @server.tool
    def pesquisar(pasta: str = "INBOX", texto: str = "", antes_do_uid: int = 0,
                  limite: int = 10) -> list[dict]:
        """Busque por texto na pasta ou liste os últimos e-mails, do mais recente ao mais antigo."""
        with mailbox(pasta) as client:
            criteria = ["TEXT", texto] if texto else ["ALL"]
            ids = client.search(criteria, charset="UTF-8" if texto else None)
            ids = sorted((i for i in ids if not antes_do_uid or i < antes_do_uid),
                         reverse=True)[:max(1, min(limite, 50))]
            if not ids:
                return []
            fields = "HEADER.FIELDS (FROM TO SUBJECT DATE)"
            records = client.fetch(ids, [f"BODY.PEEK[{fields}]", "INTERNALDATE"])
            result = []
            for uid in ids:
                if uid not in records:
                    continue
                record = records[uid]
                header = parse(record[f"BODY[{fields}]".encode()])
                result.append(dict(uid=uid, pasta=pasta, remetente=str(header.get("From", "")),
                                   assunto=str(header.get("Subject", "")),
                                   recebido=record[b"INTERNALDATE"].isoformat()))
            return result

    @server.tool
    def ler_email(uid: int, pasta: str = "INBOX", inicio: int = 0) -> dict:
        """Leia a mensagem por UID e liste seus anexos. Use proximo_inicio para continuar o texto."""
        with mailbox(pasta) as client:
            msg = message(client, uid)
        body = msg.get_body(preferencelist=("plain", "html"))
        text = body.get_content() if body else ""
        start = max(0, inicio)
        end = start + 24000
        return dict(remetente=str(msg.get("From", "")), para=str(msg.get("To", "")),
                    data=str(msg.get("Date", "")), assunto=str(msg.get("Subject", "")),
                    corpo=text[start:end], proximo_inicio=end if end < len(text) else None,
                    anexos=[dict(indice=i, nome=p.get_filename(), tipo=p.get_content_type())
                            for i, p in enumerate(msg.iter_attachments())])

    @server.tool
    def ler_anexo(uid: int, indice: int, pasta: str = "INBOX", inicio: int = 0) -> dict:
        """Recupere um anexo em blocos base64, em bytes, sem modificar a mensagem."""
        with mailbox(pasta) as client:
            parts = list(message(client, uid).iter_attachments())
        if indice < 0 or indice >= len(parts):
            raise ValueError("Índice de anexo inválido.")
        part = parts[indice]
        data = part.get_payload(decode=True)
        if data is None:
            data = part.as_bytes()
        start = max(0, inicio)
        end = start + 18000
        return dict(nome=part.get_filename(), tipo=part.get_content_type(), tamanho=len(data),
                    proximo_inicio=end if end < len(data) else None,
                    base64=base64.b64encode(data[start:end]).decode("ascii"))


if __name__ == "__main__":
    if not all(os.getenv(k) for k in ("GITHUB_OAUTH_ID", "GITHUB_OAUTH_SECRET")):
        import runpy
        runpy.run_path("/app/check.py", run_name="__main__")
    else:
        auth = GitHubProvider(client_id=os.environ["GITHUB_OAUTH_ID"],
                              client_secret=os.environ["GITHUB_OAUTH_SECRET"],
                              base_url=os.environ["RENDER_EXTERNAL_URL"])
        server = FastMCP("E-mail BGL", auth=auth)
        register(server)
        server.run(transport="http", host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
