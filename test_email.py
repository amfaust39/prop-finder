import emailer

try:
    print("Sent to:", emailer.send("Prop Finder test", "If you can read this, email works."))
except Exception as e:
    print("Failed:", e)