// SPDX-License-Identifier: GPL-2.0-or-later
// Where icons go on the grid. Cells are {col, row}; they fill up going down, then right.
// Free of GNOME imports, so the tests run it on its own.

export const MARGIN = 8;

/** The size of a cell for icons of `iconSize` pixels with two lines of `lineHeight` under them. */
export function metrics(iconSize, lineHeight = 18) {
    return {
        width: Math.max(Math.round(lineHeight * 6.2), iconSize + 48),
        height: iconSize + 2 * lineHeight + 26,
    };
}

/** As many cells as fit, and more columns to the right when there are more icons than that. */
export function gridSize(area, cell, count = 0) {
    const rows = Math.max(1, Math.floor((area.height - 2 * MARGIN) / cell.height));
    const cols = Math.max(1, Math.floor((area.width - 2 * MARGIN) / cell.width), Math.ceil(count / rows));
    return {cols, rows};
}

export const origin = ({col, row}, cell) => ({x: MARGIN + col * cell.width, y: MARGIN + row * cell.height});

export function cellAt(x, y, cell, {cols, rows}) {
    const clamp = (n, max) => Math.min(max - 1, Math.max(0, n));
    return {col: clamp(Math.floor((x - MARGIN) / cell.width), cols), row: clamp(Math.floor((y - MARGIN) / cell.height), rows)};
}

export const formatCell = ({col, row}) => `${col},${row}`;

/** A stored cell, or null for anything else. */
export function parseCell(text) {
    const match = /^(\d{1,4}),(\d{1,4})$/.exec(text ?? '');
    return match ? {col: Number(match[1]), row: Number(match[2])} : null;
}

const inside = (cell, {cols, rows}) => cell.col < cols && cell.row < rows;

export function firstFree(taken, {cols, rows}) {
    for (let col = 0; ; col++) {
        for (let row = 0; row < rows; row++) {
            if (!taken.has(formatCell({col, row})))
                return {col, row};
        }
    }
}

export function nearestFree(taken, from, size) {
    const col = Math.min(from.col, size.cols - 1), row = Math.min(from.row, size.rows - 1);
    let best = null, distance = Infinity;
    for (let c = 0; c < size.cols; c++) {
        for (let r = 0; r < size.rows; r++) {
            const d = (c - col) ** 2 + (r - row) ** 2;
            if (d < distance && !taken.has(formatCell({col: c, row: r}))) {
                best = {col: c, row: r};
                distance = d;
            }
        }
    }
    return best ?? firstFree(taken, size);
}

/**
 * A cell for every one of `ids`. `saved` has the remembered ones. Those keep their cell. One that is off the grid
 * moves in to the nearest free cell without forgetting where it was, for when the screen is that large again.
 * `fresh` are the ids whose cell the caller should write down: new ones, and those whose cell another one has.
 */
export function layout(ids, saved, size) {
    const cells = new Map(), taken = new Set(), lost = [], crowded = [], unknown = [];
    const put = (id, cell) => {
        cells.set(id, cell);
        taken.add(formatCell(cell));
    };
    for (const id of ids) {
        const cell = saved.get(id);
        if (!cell)
            unknown.push(id);
        else if (!inside(cell, size))
            lost.push(id);
        else if (taken.has(formatCell(cell)))
            crowded.push(id);
        else
            put(id, cell);
    }
    for (const id of [...crowded, ...lost])
        put(id, nearestFree(taken, saved.get(id), size));
    for (const id of unknown)
        put(id, firstFree(taken, size));
    return {cells, fresh: [...crowded, ...unknown]};
}

/** In order, one cell after the other. */
export function inOrder(ids, {rows}) {
    return new Map(ids.map((id, i) => [id, {col: Math.floor(i / rows), row: i % rows}]));
}

/** `moving` dragged by the step from `from` to `to`, keeping their shape as far as there is room. */
export function moveCells(cells, moving, from, to, size) {
    const taken = new Set();
    for (const [id, cell] of cells) {
        if (!moving.includes(id))
            taken.add(formatCell(cell));
    }
    const result = new Map();
    for (const id of moving) {
        const old = cells.get(id);
        const wanted = {
            col: Math.min(size.cols - 1, Math.max(0, old.col + to.col - from.col)),
            row: Math.min(size.rows - 1, Math.max(0, old.row + to.row - from.row)),
        };
        const cell = taken.has(formatCell(wanted)) ? nearestFree(taken, wanted, size) : wanted;
        result.set(id, cell);
        taken.add(formatCell(cell));
    }
    return result;
}

/** The icon an arrow key goes to from `from`: the nearest that way, or null. */
export function neighbour(cells, from, direction) {
    const [dx, dy] = {left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]}[direction];
    const start = cells.get(from);
    if (!start)
        return null;
    let best = null, score = Infinity;
    for (const [id, cell] of cells) {
        const along = (cell.col - start.col) * dx + (cell.row - start.row) * dy;
        if (along <= 0)
            continue;
        const aside = Math.abs((cell.col - start.col) * dy) + Math.abs((cell.row - start.row) * dx);
        const value = along + 3 * aside;
        if (value < score) {
            best = id;
            score = value;
        }
    }
    return best;
}
