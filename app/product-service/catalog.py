"""Initial sample catalog. NGN prices are stored as integer kobo."""

SAMPLE_PRODUCTS = [
    ("everyday-laptop", "Everyday Laptop", "Computers", 1250000, "A slim 14-inch laptop for work, study, and everything in between.", 18),
    ("wireless-headphones", "Wireless Headphones", "Audio", 85000, "Comfortable over-ear headphones with rich sound and a rechargeable battery.", 45),
    ("mechanical-keyboard", "Mechanical Keyboard", "Accessories", 65000, "A compact mechanical keyboard with tactile keys for your daily workflow.", 32),
    ("wireless-mouse", "Wireless Mouse", "Accessories", 18000, "A precise, comfortable wireless mouse for home and office.", 70),
    ("studio-monitor", "27-inch Studio Monitor", "Computers", 320000, "A crisp 27-inch display with a slim bezel and adjustable stand.", 16),
    ("portable-speaker", "Portable Speaker", "Audio", 45000, "Take your favourite music along with this compact Bluetooth speaker.", 40),
    ("fitness-watch", "Fitness Watch", "Wearables", 95000, "Track your everyday movement and stay connected from your wrist.", 28),
    ("creative-tablet", "Creative Tablet", "Computers", 480000, "A lightweight 10-inch tablet for reading, sketching, and streaming.", 22),
    ("smartphone", "Everyday Smartphone", "Phones", 395000, "A bright display, versatile cameras, and plenty of room for your day.", 30),
    ("digital-camera", "Digital Camera", "Photography", 750000, "Capture everyday stories with a compact interchangeable-lens camera.", 12),
    ("game-controller", "Wireless Game Controller", "Gaming", 55000, "An ergonomic wireless controller for comfortable gaming sessions.", 35),
    ("usb-microphone", "USB Studio Microphone", "Audio", 78000, "Clear voice recording for calls, podcasts, and creative projects.", 25),
    ("hd-webcam", "HD Webcam", "Accessories", 42000, "Look your best on video calls with a simple plug-and-play webcam.", 38),
    ("power-bank", "20000mAh Power Bank", "Accessories", 35000, "Keep your devices charged while you are away from a socket.", 60),
    ("portable-ssd", "1TB Portable SSD", "Accessories", 145000, "A pocket-sized solid-state drive for backups and projects on the go.", 26),
    ("wifi-router", "Dual-Band Wi-Fi Router", "Networking", 68000, "Reliable dual-band Wi-Fi for your home workspace and connected devices.", 24),
    ("laptop-stand", "Aluminium Laptop Stand", "Workspace", 28000, "Raise your screen with a sturdy, ventilated aluminium desk stand.", 48),
    ("desk-lamp", "LED Desk Lamp", "Workspace", 32000, "A simple adjustable lamp to brighten your desk and evening reading.", 42),
    ("tech-backpack", "Everyday Tech Backpack", "Workspace", 48000, "Carry your laptop and daily essentials in a practical padded backpack.", 33),
    ("usb-c-hub", "USB-C Multiport Hub", "Accessories", 38000, "Connect your workspace with a compact multiport USB-C adapter.", 50),
]


def seed_rows():
    return [
        (slug, name, category, description, price * 100, "NGN", f"/products/images/{slug}.svg", stock)
        for slug, name, category, price, description, stock in SAMPLE_PRODUCTS
    ]
