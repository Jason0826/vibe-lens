/// 【传递死码链·下】只被 dead_a 引用，而 dead_a 自己就是死的。
/// 刻度：它必须被报为"传递死码"（有引用，但引用者已死）——零引用检查永远查不到它。
String deadChainEnd() => 'end of the chain';
