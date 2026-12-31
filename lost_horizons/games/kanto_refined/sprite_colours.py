"""Staged RGB edits for the exact native and fallback palette sources."""


class SpriteColourEdits:
    def __init__(self, sources):
        self.sources = {}
        self.documents = {}
        for label, (doc, group) in sources.items():
            shared = self.documents.setdefault(doc.path, doc)
            if shared.raw != doc.raw:
                raise ValueError("Palette source changed while opening it")
            self.sources[label] = (shared, group)

    def rgb_for(self, doc, group):
        staged = self.documents.get(doc.path)
        if staged is not None and staged.raw == doc.raw:
            return staged.rgb(group)
        return doc.rgb(group)

    def previews(self):
        return {label: doc.rgb(group) for label, (doc, group) in self.sources.items()}

    def set_colour(self, label, index, rgb):
        if not 0 <= index < 4 or len(rgb) != 3 or any(not isinstance(v, int) or not 0 <= v <= 31 for v in rgb):
            raise ValueError("RGB components must be integers from 0 to 31")
        doc, group = self.sources[label]
        doc.colors[doc.groups[group][index]] = tuple(rgb)

    def reset(self, label):
        doc, group = self.sources[label]
        for index in doc.groups[group]:
            doc.colors[index] = doc.original[index]

    def changes(self):
        return {doc.path: (doc.raw, doc.replacement()) for doc in self.documents.values()
                if doc.colors != doc.original}

    def dirty(self):
        return any(doc.colors != doc.original for doc in self.documents.values())
