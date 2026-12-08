<?php
// Minimal read-only MCP server (Streamable HTTP, stateless JSON responses).
// Tools read the site's own static data, so nothing here can write or leak.
declare(strict_types=1);

const PROTOCOL_VERSION = '2025-06-18';
const SERVER_VERSION = '1.0.0';
const MAX_BODY_BYTES = 65536;
const MAX_RESULTS = 10;
$root = dirname(__DIR__);

header('Access-Control-Allow-Origin: *');
header('Access-Control-Allow-Headers: Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version');
header('Access-Control-Allow-Methods: POST, OPTIONS');
header('X-Robots-Tag: noindex');

if ($_SERVER['REQUEST_METHOD'] === 'OPTIONS') { http_response_code(204); exit; }
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    http_response_code(405);
    header('Allow: POST, OPTIONS');
    header('Content-Type: application/json');
    echo json_encode(['error' => 'Use POST with a JSON-RPC 2.0 body. See /.well-known/mcp/server-card.json']);
    exit;
}

$raw = file_get_contents('php://input', false, null, 0, MAX_BODY_BYTES + 1);
if ($raw === false || strlen($raw) > MAX_BODY_BYTES) { reply_error(null, -32600, 'Request too large'); }
$req = json_decode($raw, true);
if (!is_array($req) || ($req['jsonrpc'] ?? '') !== '2.0' || !isset($req['method']) || !is_string($req['method'])) {
    reply_error(null, -32600, 'Invalid JSON-RPC request');
}
$id = $req['id'] ?? null;
$params = is_array($req['params'] ?? null) ? $req['params'] : [];

if ($id === null) { http_response_code(202); exit; } // notification

switch ($req['method']) {
    case 'initialize':
        reply($id, [
            'protocolVersion' => PROTOCOL_VERSION,
            'capabilities' => ['tools' => ['listChanged' => false]],
            'serverInfo' => ['name' => 'sifufinds', 'title' => 'SifuFinds', 'version' => SERVER_VERSION],
            'instructions' => 'Read-only tools for SifuFinds, an African betting comparison site. 18+ only; SifuFinds does not take bets.',
        ]);
    case 'ping':
        reply($id, new stdClass());
    case 'tools/list':
        reply($id, ['tools' => tool_definitions()]);
    case 'tools/call':
        $name = $params['name'] ?? '';
        $args = is_array($params['arguments'] ?? null) ? $params['arguments'] : [];
        reply($id, call_tool((string)$name, $args, $root));
    default:
        reply_error($id, -32601, 'Method not found');
}

function tool_definitions(): array {
    return [
        [
            'name' => 'list_countries',
            'title' => 'List country guides',
            'description' => 'Lists the African countries SifuFinds has betting comparison pages for, with page URLs.',
            'inputSchema' => ['type' => 'object', 'properties' => new stdClass()],
            'annotations' => ['readOnlyHint' => true],
        ],
        [
            'name' => 'search_articles',
            'title' => 'Search betting articles',
            'description' => 'Searches SifuFinds articles (news, guides, tips) by keyword in title, excerpt and tags.',
            'inputSchema' => [
                'type' => 'object',
                'properties' => [
                    'query' => ['type' => 'string', 'description' => 'Keywords, e.g. "M-Pesa deposit Kenya"'],
                    'limit' => ['type' => 'integer', 'minimum' => 1, 'maximum' => MAX_RESULTS, 'default' => 5],
                ],
                'required' => ['query'],
            ],
            'annotations' => ['readOnlyHint' => true],
        ],
    ];
}

function call_tool(string $name, array $args, string $root): array {
    if ($name === 'list_countries') {
        $out = [];
        foreach (glob($root . '/best-betting-in-*', GLOB_ONLYDIR) ?: [] as $dir) {
            $slug = substr(basename($dir), strlen('best-betting-in-'));
            if (!preg_match('/^[a-z-]+$/', $slug)) { continue; }
            $out[] = ['country' => ucwords(str_replace('-', ' ', $slug)),
                      'url' => "https://sifufinds.com/best-betting-in-$slug/"];
        }
        return tool_text(json_encode($out, JSON_UNESCAPED_SLASHES));
    }
    if ($name === 'search_articles') {
        $q = strtolower(trim((string)($args['query'] ?? '')));
        if ($q === '' || strlen($q) > 100) { return tool_text('Provide a query of 1-100 characters.', true); }
        $limit = max(1, min(MAX_RESULTS, (int)($args['limit'] ?? 5)));
        $data = json_decode((string)@file_get_contents($root . '/blog/posts.json'), true);
        $terms = preg_split('/\s+/', $q);
        $hits = [];
        foreach (($data['posts'] ?? []) as $p) {
            $hay = strtolower(($p['title'] ?? '') . ' ' . ($p['excerpt'] ?? '') . ' ' . json_encode($p['tags'] ?? []));
            foreach ($terms as $t) { if (strpos($hay, $t) === false) { continue 2; } }
            $hits[] = ['title' => $p['title'] ?? '', 'category' => $p['category'] ?? '',
                       'published' => $p['published_at'] ?? '', 'excerpt' => $p['excerpt'] ?? '',
                       'url' => 'https://sifufinds.com/blog/' . ($p['slug'] ?? '') . '/'];
        }
        usort($hits, fn($a, $b) => strcmp($b['published'], $a['published']));
        return tool_text(json_encode(array_slice($hits, 0, $limit), JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE));
    }
    return tool_text('Unknown tool', true);
}

function tool_text(string $text, bool $isError = false): array {
    return ['content' => [['type' => 'text', 'text' => $text]], 'isError' => $isError];
}
function reply($id, $result): void {
    header('Content-Type: application/json');
    echo json_encode(['jsonrpc' => '2.0', 'id' => $id, 'result' => $result], JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
    exit;
}
function reply_error($id, int $code, string $msg): void {
    header('Content-Type: application/json');
    echo json_encode(['jsonrpc' => '2.0', 'id' => $id, 'error' => ['code' => $code, 'message' => $msg]]);
    exit;
}
