from app.parsing.registry import registry
from app.parsing.templates.swiggy import SwiggyParser
from app.parsing.templates.uber import UberParser
from app.parsing.templates.spotify import SpotifyParser

# Register initial merchant templates
registry.register(SwiggyParser())
registry.register(UberParser())
registry.register(SpotifyParser())
