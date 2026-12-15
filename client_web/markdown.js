// All model text is rendered as text nodes, never as executable HTML.
export function renderMarkdown(container, source) {
    container.replaceChildren();
    const inline = (parent, value) => {
        for (const piece of value.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)) {
            if (piece.startsWith('**') && piece.endsWith('**')) {
                const strong = document.createElement('strong');
                strong.textContent = piece.slice(2, -2);
                parent.append(strong);
            } else if (piece.startsWith('`') && piece.endsWith('`')) {
                const code = document.createElement('code');
                code.textContent = piece.slice(1, -1);
                parent.append(code);
            } else parent.append(document.createTextNode(piece));
        }
    };
    const lines = source.replace(/\r\n/g, '\n').split('\n');
    const cells = line => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map(s => s.trim());
    let list = null;
    for (let i = 0; i < lines.length; i++) {
        const line = lines[i].trim();
        if (!line) { list = null; continue; }
        if (line.includes('|') && i + 1 < lines.length && /^\|?\s*:?-{3,}/.test(lines[i + 1].trim()) && cells(lines[i + 1]).every(c => /^:?-{3,}:?$/.test(c))) {
            list = null;
            const wrapper = document.createElement('div');
            wrapper.className = 'table-scroll';
            wrapper.tabIndex = 0;
            wrapper.setAttribute('role', 'region');
            wrapper.setAttribute('aria-label', 'Inventory results');
            const table = document.createElement('table');
            const head = table.createTHead().insertRow();
            for (const value of cells(line)) {
                const th = document.createElement('th');
                th.scope = 'col';
                inline(th, value);
                head.append(th);
            }
            const body = table.createTBody();
            i += 2;
            while (i < lines.length && lines[i].trim() && lines[i].includes('|')) {
                const row = body.insertRow();
                for (const value of cells(lines[i])) inline(row.insertCell(), value);
                i++;
            }
            i--;
            wrapper.append(table);
            container.append(wrapper);
            continue;
        }
        const bullet = line.match(/^([-*]|\d+[.)])\s+(.+)$/);
        if (bullet) {
            const tag = /^\d/.test(bullet[1]) ? 'OL' : 'UL';
            if (!list || list.tagName !== tag) {
                list = document.createElement(tag.toLowerCase());
                container.append(list);
            }
            const li = document.createElement('li');
            inline(li, bullet[2]);
            list.append(li);
            continue;
        }
        list = null;
        const heading = line.match(/^#{1,6}\s+(.+)$/);
        const element = document.createElement(heading ? 'h3' : 'p');
        inline(element, heading ? heading[1] : line);
        container.append(element);
    }
}
