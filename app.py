"""Streamlit entrypoint shim — `streamlit run app.py [-- --repo <path>]`.

The actual dashboard lives in wattclaw/dashboard.py. This file just delegates
so users can use the conventional `streamlit run app.py` invocation.
"""
from wattclaw.dashboard import main

if __name__ == "__main__":
    main()
