#[test]
fn path_dependency_inherits_its_workspace() {
    assert_eq!(member::platform(), "unix");
}
