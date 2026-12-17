// SPDX-License-Identifier: Apache-2.0
//! Malformed STEP files: cyclic references, deep nesting, huge counts. Must give Err or an
//! empty model, never a panic or a stack overflow.
use surfcore::step_read::read_step;

fn wrap(data: &str) -> String {
    format!("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\n{data}\nENDSEC;\nEND-ISO-10303-21;\n")
}

#[test]
fn cyclic_references_do_not_overflow() {
    let data = "#1=VERTEX_POINT('',#1);\n#2=VECTOR('',#2,1.);\n#3=SURFACE_CURVE('',#3,(),.T.);\n\
        #4=CIRCLE('',#5,1.);\n#5=AXIS2_PLACEMENT_3D('',#6,#2,#2);\n#6=VERTEX_POINT('',#6);\n\
        #7=EDGE_CURVE('',#1,#1,#3,.T.);\n#8=ORIENTED_EDGE('',*,*,#7,.T.);\n#9=EDGE_LOOP('',(#8));\n\
        #10=FACE_OUTER_BOUND('',#9,.T.);\n#11=PLANE('',#5);\n#12=ADVANCED_FACE('',(#10),#11,.T.);";
    let r = read_step(&wrap(data));
    // either an error or a (degenerate) model: the point is that it returns
    let _ = r;
}

#[test]
fn deep_parentheses_are_an_error() {
    let n = 200_000;
    let data = format!("#1=FOO({}{});", "(".repeat(n), ")".repeat(n));
    assert!(read_step(&wrap(&data)).is_err());
    let data = format!("#1=FOO({}", "A(".repeat(n));
    assert!(read_step(&wrap(&data)).is_err());
}

#[test]
fn huge_knot_multiplicity_is_an_error_or_skipped() {
    let data = "#1=CARTESIAN_POINT('',(0.,0.,0.));\n#2=CARTESIAN_POINT('',(1.,0.,0.));\n\
        #3=B_SPLINE_CURVE_WITH_KNOTS('',1,(#1,#2),.UNSPECIFIED.,.F.,.F.,(1.E30,1.E30),(0.,1.),.UNSPECIFIED.);";
    let r = read_step(&wrap(data)).unwrap();
    assert!(r.curves.is_empty());
    let data = data.replace("1.E30,1.E30", "-1,-1");
    assert!(read_step(&wrap(&data)).unwrap().curves.is_empty());
}

#[test]
fn short_records_are_no_panic() {
    let data = "#1=B_SPLINE_CURVE_WITH_KNOTS('');\n#2=B_SPLINE_SURFACE_WITH_KNOTS('',1);\n#3=();\n\
        #4=(B_SPLINE_CURVE() B_SPLINE_CURVE_WITH_KNOTS());\n#5=ADVANCED_FACE('',(),#2,.T.);";
    let _ = read_step(&wrap(data));
}

#[test]
fn curves_that_refer_to_each_other_end() {
    let free = "#20=CARTESIAN_POINT('',(0.,0.,0.));#21=CARTESIAN_POINT('',(1.,0.,0.));#30=GEOMETRIC_CURVE_SET('',(#1));";
    // two surface curves, each the other's 3D curve
    let _ = read_step(&wrap(&format!("{free}#1=SURFACE_CURVE('',#2,(),.CURVE_3D.);#2=SURFACE_CURVE('',#1,(),.CURVE_3D.);")));
}

#[test]
fn trimmed_curves_that_refer_to_each_other_end() {
    let free = "#20=CARTESIAN_POINT('',(0.,0.,0.));#21=CARTESIAN_POINT('',(1.,0.,0.));#30=GEOMETRIC_CURVE_SET('',(#1));";
    // trimmed curves cut at points, each the other's basis; one that is its own basis
    let _ = read_step(&wrap(&format!("{free}#1=TRIMMED_CURVE('',#2,(#20),(#21),.T.,.CARTESIAN.);#2=TRIMMED_CURVE('',#1,(#20),(#21),.T.,.CARTESIAN.);")));
    let _ = read_step(&wrap(&format!("{free}#1=TRIMMED_CURVE('',#1,(#20),(#21),.T.,.CARTESIAN.);")));
    // a composite curve of itself
    let _ = read_step(&wrap(&format!("{free}#1=COMPOSITE_CURVE('',(#3,#3,#3),.F.);#3=COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,.T.,#1);")));
}
