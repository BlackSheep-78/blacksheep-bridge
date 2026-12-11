<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
echo json_encode(array(
    'ok' => true,
    'service' => 'blacksheep-bridge',
    'message' => 'Bridge endpoint is working'
));