"""Logica della chat, senza dipendenze dall'interfaccia."""
from dataclasses import dataclass, field

from nux.core import context, creation, reading
from nux.core.attachments import text_tokens
from nux.llm import adapter, capabilities, client

AT_ONCE = 60_000  # token di documenti da leggere insieme: oltre, si va a blocchi
BLOCK = 20_000  # token di un blocco
NOTES = (150, 3000)  # token degli appunti di un blocco: minimo e massimo
AGAIN = 8000  # token di un documento lungo da rileggere per le domande dopo
DOCUMENTS = ("Quando usi un documento con pagine o slide numerate, indica da dove "
             "viene ogni informazione, per esempio (p. 12). Se l'utente chiede un "
             "riassunto, copri tutto il documento, dall'inizio alla fine.")
READ = ("Questa è una parte di un documento più lungo, {part}. Prendi appunti brevi "
        "e fedeli su tutti i suoi argomenti: concetti, definizioni, dati, formule "
        "ed esempi, con il numero di pagina o di slide. Non aggiungere altro e non "
        "rispondere ancora. Dai più spazio a ciò che serve a questa richiesta "
        "dell'utente: «{question}»\n\n{text}")


@dataclass
class Turn:
    question: str
    files: list = field(default_factory=list)  # Attachment
    answer: str = ""
    created: creation.Created | None = None
    replaced: bool = False  # esiste una versione più recente del file

    def _answer(self):
        """Un file sostituito da una versione nuova si cita soltanto."""
        if not self.created:
            return self.answer
        if self.replaced:
            return f"(Ho creato il file «{self.created.name}».)"
        return f"File «{self.created.name}»:\n\n{self.created.content}"

    def documents(self):
        return [file for file in self.files if file.text]

    def text_size(self):
        """I token senza gli allegati."""
        return text_tokens(self.question) + text_tokens(self._answer())

    def messages(self, see, texts=None):
        """see: il modello legge le immagini. texts: che cosa dare dei documenti."""
        texts = texts or [file.digest or file.text for file in self.documents()]
        texts, parts, images = iter(texts), [], []
        for file in self.files:
            note = f" ({file.note})" if file.note else ""
            if file.text:
                parts.append(f"Documento allegato «{file.name}»{note}:\n{next(texts)}")
            elif see:
                parts.append(f"Immagini allegate da «{file.name}»{note}.")
                images += file.images
        question = {"role": "user", "content": "\n\n".join([*parts, self.question])}
        if images:
            question["images"] = images
        yield question
        if self._answer():
            yield {"role": "assistant", "content": self._answer()}


def _picture_tokens(files):
    return sum(file.tokens for file in files if file.images)


class Chat:
    def __init__(self, history=()):
        self.created = None  # il file dell'ultima risposta
        self.history = list(history)  # i turni con una risposta

    def ask(self, model, text, thinking, length, stop, about="", files=(),
            create="", source=None, most=context.SMALL):
        """about: chi è l'utente e come vuole le risposte.

        create: il tipo di file da scrivere; source: il file da modificare.
        most: il contesto più grande che il PC regge con questo modello.
        """
        caps = capabilities.detect(model)
        turn = Turn(creation.request(create, text, source), list(files))
        if not caps.images and any(file.images for file in files):
            raise ValueError("questo modello non legge le immagini, "
                             "scegline un altro o togli l'allegato")
        self.created = None
        request = adapter.build(caps, thinking, "standard" if create else length)
        self._mark_replaced(source)
        # per ultime le scelte del pannello, che prevalgono sul profilo
        documents = any(reading.label(file.text) for past in (*self.history, turn)
                        for file in past.documents())
        content = "\n".join(part for part in (
            about, documents and DOCUMENTS, request.system,
            creation.PROMPTS.get(create)) if part)
        system = [{"role": "system", "content": content}] if content else []

        space = most - context.answer_space(most)
        room = (space - text_tokens(content) - turn.text_size()
                - _picture_tokens(files))
        if room < 0:
            raise ValueError(f"messaggio e allegati superano lo spazio di circa "
                             f"{-room} token su {space}: togli un file, accorcia "
                             "il testo o usa un modello più leggero")
        yield from self._study(model, caps, turn, text, room, space, most, stop)
        if stop.is_set():
            return
        room -= sum(text_tokens(file.digest or file.text)
                    for file in turn.documents())
        recent, forgotten, partial = self._recent(room, text, caps.images)
        messages = [*system, *recent, *turn.messages(caps.images)]
        size = _picture_tokens(files) + sum(
            text_tokens(message["content"]) for message in messages) + sum(
            _picture_tokens(past.files) for past in self.history[forgotten:])
        reply = shown = ""
        for kind, piece in client.stream_chat(
                model, messages, request.think, stop,
                context.choose(model, size, most)):
            if kind == "body":
                reply += piece
                if create:
                    content = creation.preview(create, reply)
                    if not content.startswith(shown):
                        continue  # il testo finale arriva con il file
                    kind, piece, shown = "file", content[len(shown):], content
            yield kind, piece
        if forgotten:
            yield "notice", (f"\n\n*Lo spazio è finito: per questa risposta il "
                             f"modello non ha letto i primi {forgotten} messaggi "
                             "della chat.*" if forgotten > 1 else
                             "\n\n*Lo spazio è finito: per questa risposta il "
                             "modello non ha letto il primo messaggio della chat.*")
        if partial:
            names = ", ".join(f"«{name}»" for name in partial)
            yield "notice", (f"\n\n*Di {names} il modello ha riletto solo gli appunti "
                             "e le parti più vicine alla domanda. Per rileggerlo "
                             "tutto, allegalo di nuovo.*")
        if not caps.images and any(
                file.images for past in self.history[forgotten:] for file in past.files):
            yield "notice", ("\n\n*Questo modello non legge le immagini allegate "
                             "in precedenza.*")
        # il ragionamento non viene rimandato al modello successivo
        if create and not stop.is_set():
            self.created = creation.finish(create, reply, text, source)
            self.history.append(Turn(text, turn.files, created=self.created))
        elif reply and not create:
            turn.answer = reply
            self.history.append(turn)

    def _study(self, model, caps, turn, question, room, space, most, stop):
        """Legge a blocchi i documenti troppo lunghi e ne tiene gli appunti."""
        whole = min(room, AT_ONCE)
        rest = sorted(turn.documents(), key=lambda file: file.tokens)
        long = []
        while sum(file.tokens for file in rest) > whole:
            long.append(rest.pop())
        if not long:
            return
        budget = (whole - sum(file.tokens for file in rest)) // len(long)
        size = min(space, BLOCK) - text_tokens(READ + question) - 100
        think = adapter.build(caps, "off", "standard").think
        for file in long:
            blocks = reading.blocks(file.text, size) if size > 500 else []
            if not blocks or budget // len(blocks) < NOTES[0]:
                raise ValueError(f"«{file.name}» è troppo lungo per questo modello: "
                                 "dividilo o usa un modello più leggero")
            notes = min(budget // len(blocks) - 20, NOTES[1])
            digest, waiting = [], blocks[::-1]
            spare = budget - (notes + 20) * len(blocks)  # per i blocchi da dividere
            while waiting:
                block = waiting.pop()
                part = reading.label(block) or "senza numeri di pagina"
                step = f"parte {len(digest) + 1} di {len(digest) + 1 + len(waiting)}"
                yield "progress", f"Leggo «{file.name}», {part} ({step})"
                yield "thought", f"«{file.name}», {part}\n"
                prompt = READ.format(part=part, question=question, text=block)
                written, cut = "", False
                for kind, piece in client.stream_chat(
                        model, [{"role": "user", "content": prompt}], think, stop,
                        context.choose(model, text_tokens(prompt), most), notes):
                    cut = cut or kind == "cut"
                    if kind == "body":
                        written += piece
                        yield "thought", piece
                if stop.is_set():
                    return
                yield "thought", "\n\n"
                half = text_tokens(block) // 2 + 1
                halves = reading.blocks(block, half) if cut and half > 500 else []
                if len(halves) > 1 and spare >= notes * (len(halves) - 1):
                    # gli appunti si fermano a metà: si rilegge in parti più piccole
                    spare -= notes * (len(halves) - 1)
                    waiting += halves[::-1]
                    continue
                if cut:
                    yield "notice", (f"\n\n**Gli appunti su {part} di «{file.name}» "
                                     "non sono completi: può mancare qualcosa.**")
                spare += notes - min(text_tokens(written), notes)
                if written.strip():
                    digest.append(f"[Appunti, {part}]\n{written.strip()}")
                else:
                    yield "notice", (f"\n\n**Il modello non ha letto {part} di "
                                     f"«{file.name}» ({step}).**")
            if not digest:
                raise ValueError(f"il modello non è riuscito a leggere «{file.name}»")
            file.digest = "\n\n".join(digest)
        yield "progress", "Ho letto tutto, preparo la risposta"

    def _mark_replaced(self, source):
        """source è nella richiesta, quindi non serve ripeterlo nella storia."""
        files = [past.created for past in self.history if past.created]
        old = {file.source for file in files} | {source.id if source else 0}
        for past in self.history:
            past.replaced = bool(past.created and past.created.id in old)

    def current(self):
        """Il tipo dell'ultimo file creato, oppure ""."""
        return next((past.created.kind for past in reversed(self.history)
                     if past.created), "")

    def undo(self, file):
        """Il file annullato sparisce da ciò che il modello rilegge."""
        self.history = [past for past in self.history
                        if not past.created or past.created.id != file]

    def _recent(self, room, question, see):
        """I messaggi degli ultimi turni che ci stanno, senza buchi in mezzo.

        Restituisce anche quanti turni restano fuori e i documenti dati in parte.
        """
        kept, partial, count = [], [], 0
        for past in reversed(self.history):
            room -= past.text_size() + (_picture_tokens(past.files) if see else 0)
            documents = past.documents()
            whole = sum(file.tokens for file in documents)
            texts = [file.text for file in documents]
            if any(file.digest for file in documents) or whole > room:
                budget = min(room, AGAIN) // max(len(documents), 1)
                texts = [self._part(file, question, budget) for file in documents]
                whole = sum(map(text_tokens, texts))
                partial += [file.name for file in documents]
            if room < 0 or whole > room:
                break
            room -= whole
            count += 1
            kept = [*past.messages(see, texts), *kept]
        else:
            return kept, 0, partial
        return kept, len(self.history) - count, [
            file.name for past in self.history[len(self.history) - count:]
            for file in past.documents() if file.name in partial]

    @staticmethod
    def _part(file, question, budget):
        if file.tokens <= budget:
            return file.text
        digest = file.digest if text_tokens(file.digest) < budget / 2 else ""
        found = reading.relevant(
            file.text, question, budget - text_tokens(digest) - 20)
        return "\n\n".join(part for part in (
            digest, "Parti del documento più vicine alla domanda:", found) if part)
