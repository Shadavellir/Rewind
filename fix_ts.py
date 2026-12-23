with open('src/pages/WatchlistTab.tsx', 'r', encoding='utf8') as f:
    lines = f.readlines()

# Rewrite lines 93-104 (1-indexed: 93-104, 0-indexed: 92-103)
# Replace the debounced resize useEffect block with proper try-catch structure

new_block = [
    '  useEffect(() => {\n',
    '    const handler = () => {\n',
    '      clearTimeout(resizeRef.current);\n',
    '      resizeRef.current = window.setTimeout(() => {\n',
    '        try { const w = document.documentElement.clientWidth; setColumns(Math.max(1, Math.floor(w / 172)); } catch { /* ignore */ }\n',
    '        }, 150);\n',
    '    };\n',
    '    window.addEventListener("resize", handler);\n',
    '    return () => window.removeEventListener("resize", handler);\n',
    '  }, []);\n',
]

# Keep lines 0-92 (first 93 lines), then new block, then lines from 104 onward
result = lines[:93] + new_block + lines[104:]

with open('src/pages/WatchlistTab.tsx', 'w', encoding='utf8') as f:
    f.writelines(result)
print('Fixed line 97-100 area')