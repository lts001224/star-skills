import com.sun.source.tree.*;
import com.sun.source.util.*;
import javax.tools.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.stream.*;

class SourceInventory extends TreeScanner<Void,Void> {
    CompilationUnitTree unit;
    SourcePositions positions;
    String file, owner="",method="",prefix="";
    int warnings=0;
    boolean controller=false;
    void emit(Tree node,String... values) {
        long pos=positions.getStartPosition(unit,node);
        List<String> row=new ArrayList<>(List.of(file,""+unit.getLineMap().getLineNumber(pos),owner,method));
        Collections.addAll(row,values);
        System.out.println(row.stream().map(s->Base64.getEncoder().encodeToString(s.getBytes(StandardCharsets.UTF_8))).collect(Collectors.joining("\t")));
    }
    String name(AnnotationTree a){return a.getAnnotationType().toString().replaceAll("^.*\\.","");}
    List<String> args(AnnotationTree a,String key){
        List<String> out=new ArrayList<>();
        for(ExpressionTree x:a.getArguments()){
            String k="value";
            if(x instanceof AssignmentTree as){ k=as.getVariable().toString(); x=as.getExpression();}
            if(!k.equals(key) && !(key.equals("value") && k.equals("path")))continue;
            List<? extends ExpressionTree> parts=x instanceof NewArrayTree arr?arr.getInitializers():List.of(x);
            for(ExpressionTree item:parts){
                if(item instanceof LiteralTree literal)out.add(""+literal.getValue());
                else if(key.equals("method"))out.add(item.toString().replaceAll("^.*\\.",""));
                else out.add("<dynamic>");
            }
        }
        return out.isEmpty()?List.of(""):out;
    }
    public Void visitClass(ClassTree c,Void v){
        String old=owner,base=prefix;
        boolean previous=controller;
        owner=c.getSimpleName().toString();prefix="";controller=false;
        for(var a:c.getModifiers().getAnnotations()){
            if(Set.of("Controller","RestController").contains(name(a)))controller=true;
            if(name(a).equals("RequestMapping")) {
                var paths=args(a,"value");prefix=paths.size()==1?paths.get(0):"<dynamic>";
                if(!args(a,"method").equals(List.of("")))prefix="<dynamic>";
            }
        }
        super.visitClass(c,v);
        owner=old;prefix=base;controller=previous;return null;
    }
    public Void visitMethod(MethodTree m,Void v){
        String old=method;method=m.getName().toString();
        for(var a:m.getModifiers().getAnnotations()){
            String n=name(a);
            if(controller && n.matches("(Request|Get|Post|Put|Delete|Patch)Mapping")){
                var verbs=n.equals("RequestMapping")?args(a,"method"):List.of(n.replace("Mapping","").toUpperCase(Locale.ROOT));
                for(var verb:verbs)for(var suffix:args(a,"value")){
                    String path=("/"+prefix+"/"+suffix).replaceAll("/+","/").replaceAll("(?<=.)/$","");
                    emit(a,"api",verb.isEmpty()?"ANY":verb,path,m.getParameters().stream().map(p->p.getName().toString()).collect(Collectors.joining(",")));
                }
            }
            if(n.matches("NotNull|NotBlank|NotEmpty|Size|Min|Max|Positive|Email"))emit(a,"validation",n);
        }
        super.visitMethod(m,v);method=old;return null;
    }
    public Void visitVariable(VariableTree var,Void v){
        if(var.getInitializer() instanceof LiteralTree lit && lit.getValue() instanceof Number && var.getName().toString().matches("[A-Z_]+(LIMIT|MAX|MIN)[A-Z_]*"))
            emit(var,"constant",var.getName().toString(),lit.toString());
        for(var a:var.getModifiers().getAnnotations())
            if(name(a).matches("NotNull|NotBlank|NotEmpty|Size|Min|Max|Positive|Email"))emit(a,"validation",name(a),var.getName().toString());
        return super.visitVariable(var,v);
    }
    public Void visitIf(IfTree node,Void v){
        if(controller || owner.endsWith("ServiceImpl")){
            StatementTree s=node.getThenStatement();
            if(s instanceof BlockTree block && !block.getStatements().isEmpty())s=block.getStatements().get(block.getStatements().size()-1);
            if(s instanceof ReturnTree || s instanceof ThrowTree){
                List<String> tokens=new ArrayList<>();
                new TreeScanner<Void,Void>(){
                    public Void visitMemberSelect(MemberSelectTree x,Void unused){
                        tokens.add(x.getIdentifier().toString());return super.visitMemberSelect(x,unused);
                    }
                }.scan(node.getCondition(),null);
                if(s instanceof ReturnTree r && r.getExpression() instanceof MethodInvocationTree call)
                    tokens.add(call.getMethodSelect().toString().replaceAll("^.*\\.",""));
                emit(node,"candidate",String.join(",",tokens),s.getKind().name());
            }
        }
        return super.visitIf(node,v);
    }
    public static void main(String[] argv)throws Exception {
        var scan=new SourceInventory();
        Path root=Path.of(argv[0]);
        var compiler=ToolProvider.getSystemJavaCompiler();
        try(var fm=compiler.getStandardFileManager(null,Locale.ROOT,StandardCharsets.UTF_8)){
            var paths=Files.readAllLines(Path.of(argv[1])).stream().map(root::resolve).toList();
            var task=(JavacTask)compiler.getTask(null,fm,d->{if(d.getKind()==Diagnostic.Kind.ERROR)scan.warnings++;},List.of("-proc:none"),null,fm.getJavaFileObjectsFromPaths(paths));
            scan.positions=Trees.instance(task).getSourcePositions();
            for(var u:task.parse()){
                scan.unit=u;scan.file=root.relativize(Path.of(u.getSourceFile().toUri())).toString().replace('\\','/');
                scan.scan(u,null);
            }
        }
        System.out.println("errors="+scan.warnings);
    }
}
