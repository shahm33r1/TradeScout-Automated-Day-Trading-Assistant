"""Early Momentum paper trader.

Trades the Early Momentum Scanner's confirmed breakouts on ONE separate Alpaca PAPER
account (the user's "Early Momentum" account), with a trailing stop on every buy and
a mandatory flat-by sale before the close. It runs in its own cloud environment that
holds only that account's key.

The scanner package (early_momentum) stays read-only and never imports this package.
"""
