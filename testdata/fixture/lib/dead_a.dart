/// 【传递死码链·上】没有任何文件引用它——但它引用了 dead_b。
/// 刻度：它必须被报为"零引用孤儿"。
import 'dead_b.dart';

String deadChainStart() => deadChainEnd();
